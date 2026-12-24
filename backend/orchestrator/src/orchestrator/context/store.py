"""Context Store (Phase 4).

Shared memory for a workflow run (Requirement 4). Agent outputs are written to Redis
for fast reads and to PostgreSQL for durability, keyed by workflow instance and task
step. The stored context is held under a 128,000-token ceiling, and when a workflow
finishes its context is retained in PostgreSQL for 30 days before deletion.

Redis keys follow the schema in the design document: ``ctx:{workflow_id}:{step_id}``.
Each workflow also has a Redis SET, ``ctxkeys:{workflow_id}``, holding its step ids, so
a read touches only that workflow's keys rather than walking the keyspace (the
execution runbook's Phase 4 note; KEYS and SCAN both scale with the whole keyspace).

Summarisation is deterministic: specialized agents are deterministic stubs rather than
live model calls, so older entries are compressed by truncation with an explicit
marker. This keeps the token bound provable and every run reproducible.
"""
from __future__ import annotations

import json
from typing import Any

import orjson
import tiktoken

from orchestrator.config import settings

# Marker appended to an entry that has been compressed to stay within the ceiling.
SUMMARY_MARKER = "...[summarized]"

# Entry key from the design document's Redis key schema.
CONTEXT_KEY = "ctx:{workflow_id}:{step_id}"
# Per-workflow SET of the step ids stored under CONTEXT_KEY.
CONTEXT_INDEX_KEY = "ctxkeys:{workflow_id}"
# Cached Search API results (design document key schema), and their per-workflow SET.
SEARCH_KEY = "search:{workflow_id}:{query_hash}"
SEARCH_INDEX_KEY = "searchkeys:{workflow_id}"

# Character budget for the context summary sent alongside a search (Requirement 6.4).
CONTEXT_SUMMARY_CHARS = 2000


def serialize(value: Any) -> bytes:
    return orjson.dumps(value)


def deserialize(raw: bytes | str) -> Any:
    return orjson.loads(raw)


def summarize_context(context: dict, max_chars: int = CONTEXT_SUMMARY_CHARS) -> str:
    """Deterministic, bounded summary of a workflow's context.

    Same approach as entry summarisation: a stable rendering (steps and keys sorted)
    truncated with the summary marker, so the same context always yields the same
    summary. Rendered with the standard library, which accepts any value, so building
    a summary can never be the reason a search fails.
    """
    if not context:
        return ""
    text = json.dumps(
        context, sort_keys=True, default=str, ensure_ascii=False, separators=(",", ":")
    )
    if len(text) > max_chars:
        text = text[:max_chars] + SUMMARY_MARKER
    return text


class ContextStore:
    """Redis + PostgreSQL context management for a workflow instance."""

    MAX_TOKENS = settings.context_max_tokens        # 128,000 (Requirement 4.3)
    RETENTION_DAYS = settings.context_retention_days  # 30 (Requirement 4.4)
    # The design document triggers summarisation at 90% of the ceiling.
    SUMMARIZE_AT = 0.9

    def __init__(self, redis_client, pg_pool) -> None:
        self.redis = redis_client
        self.pg_pool = pg_pool
        self.tokenizer = tiktoken.get_encoding("cl100k_base")

    # ------------------------------------------------------------------ #
    # Writing
    # ------------------------------------------------------------------ #
    async def store_agent_output(
        self, workflow_id: str, step_id: str, output: dict
    ) -> None:
        """Store an agent's output under (workflow_id, step_id).

        Written to Redis for fast reads and to PostgreSQL for durability, then the
        token ceiling is re-checked (Requirements 4.1, 4.2, 4.3).
        """
        key = CONTEXT_KEY.format(workflow_id=workflow_id, step_id=step_id)
        await self.redis.set(key, serialize(output))
        await self.redis.sadd(CONTEXT_INDEX_KEY.format(workflow_id=workflow_id), step_id)
        await self._persist_to_pg(workflow_id, step_id, output)
        await self._enforce_token_limit(workflow_id)

    async def _persist_to_pg(
        self, workflow_id: str, step_id: str, output: dict
    ) -> None:
        """Upsert the entry into workflow_context.

        The table's UNIQUE(workflow_id, step_id) makes re-storing the same step an
        update rather than a duplicate row.
        """
        token_count = self._count_tokens(output)
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO workflow_context
                    (workflow_id, step_id, data, token_count)
                VALUES ($1::uuid, $2, $3::jsonb, $4)
                ON CONFLICT (workflow_id, step_id) DO UPDATE
                    SET data = EXCLUDED.data,
                        token_count = EXCLUDED.token_count,
                        created_at = NOW()
                """,
                workflow_id,
                step_id,
                serialize(output).decode(),
                token_count,
            )

    # ------------------------------------------------------------------ #
    # Reading
    # ------------------------------------------------------------------ #
    async def get_context(self, workflow_id: str) -> dict:
        """Return every stored entry for a workflow, keyed by step id.

        Reads come from Redis to stay inside the 50 ms budget (Requirement 4.5).
        The workflow's step-id SET names exactly which keys to fetch, so the cost
        depends on this workflow's entries alone, not on the size of the keyspace.
        """
        step_ids = await self._indexed_step_ids(workflow_id)
        if not step_ids:
            return {}

        keys = [
            CONTEXT_KEY.format(workflow_id=workflow_id, step_id=step_id)
            for step_id in step_ids
        ]
        values = await self.redis.mget(keys)
        context: dict[str, Any] = {}
        for step_id, data in zip(step_ids, values):
            if data is None:
                continue
            context[step_id] = deserialize(data)
        return context

    async def _indexed_step_ids(self, workflow_id: str) -> list[str]:
        members = await self.redis.smembers(
            CONTEXT_INDEX_KEY.format(workflow_id=workflow_id)
        )
        return sorted(m.decode() if isinstance(m, bytes) else m for m in members)

    @staticmethod
    def _step_id_from_key(key: bytes | str) -> str:
        text = key.decode() if isinstance(key, bytes) else key
        return text.split(":")[-1]

    # ------------------------------------------------------------------ #
    # Token ceiling
    # ------------------------------------------------------------------ #
    def _count_tokens(self, context: Any) -> int:
        """Token count of a context structure, using the cl100k_base encoding."""
        return len(self.tokenizer.encode(str(context)))

    async def _enforce_token_limit(self, workflow_id: str) -> None:
        """Summarise older entries when the context approaches the ceiling.

        Property 13 requires the total never to exceed MAX_TOKENS, so summarisation
        continues until the whole context is back inside the bound.
        """
        context = await self.get_context(workflow_id)
        if self._count_tokens(context) <= self.MAX_TOKENS * self.SUMMARIZE_AT:
            return
        await self._summarize_oldest_entries(workflow_id, context)

    async def _summarize_oldest_entries(
        self, workflow_id: str, context: dict
    ) -> None:
        """Compress entries oldest-first until the context fits the ceiling.

        Deterministic by design: each compressed entry is replaced by a truncated
        rendering of itself plus a marker, so the same inputs always produce the same
        stored context.
        """
        order = await self._step_order(workflow_id, list(context))
        target = int(self.MAX_TOKENS * self.SUMMARIZE_AT)

        for step_id in order:
            if self._count_tokens(context) <= target:
                break
            entry = context.get(step_id)
            if entry is None or self._is_summarized(entry):
                continue
            summary = self._summarize_entry(entry)
            context[step_id] = summary
            await self._replace_entry(workflow_id, step_id, summary)

        # A single entry can still be over the ceiling on its own; shrink the oldest
        # remaining entries further until the whole context is inside the bound.
        for step_id in order:
            if self._count_tokens(context) <= self.MAX_TOKENS:
                break
            entry = context.get(step_id)
            if entry is None:
                continue
            shrunk = self._summarize_entry(entry, max_chars=200)
            context[step_id] = shrunk
            await self._replace_entry(workflow_id, step_id, shrunk)

    @staticmethod
    def _is_summarized(entry: Any) -> bool:
        return isinstance(entry, dict) and entry.get("summarized") is True

    def _summarize_entry(self, entry: Any, max_chars: int = 2000) -> dict:
        """Deterministically compress one entry to a bounded rendering of itself."""
        text = str(entry)
        if len(text) > max_chars:
            text = text[:max_chars] + SUMMARY_MARKER
        return {"summarized": True, "summary": text}

    async def _replace_entry(
        self, workflow_id: str, step_id: str, entry: dict
    ) -> None:
        """Overwrite one entry in both Redis and PostgreSQL."""
        key = CONTEXT_KEY.format(workflow_id=workflow_id, step_id=step_id)
        await self.redis.set(key, serialize(entry))
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE workflow_context
                   SET data = $3::jsonb, token_count = $4
                 WHERE workflow_id = $1::uuid AND step_id = $2
                """,
                workflow_id,
                step_id,
                serialize(entry).decode(),
                self._count_tokens(entry),
            )

    async def _step_order(self, workflow_id: str, step_ids: list[str]) -> list[str]:
        """Step ids oldest first, using the durable created_at ordering."""
        async with self.pg_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT step_id FROM workflow_context
                 WHERE workflow_id = $1::uuid
                 ORDER BY created_at ASC, id ASC
                """,
                workflow_id,
            )
        ordered = [r["step_id"] for r in rows if r["step_id"] in set(step_ids)]
        # Include anything present in Redis but not yet ordered by the database.
        ordered += [s for s in step_ids if s not in set(ordered)]
        return ordered

    # ------------------------------------------------------------------ #
    # Completion and retention
    # ------------------------------------------------------------------ #
    async def mark_workflow_complete(self, workflow_id: str) -> None:
        """Stamp the retention deadline in PostgreSQL and clear Redis.

        Context survives in PostgreSQL for 30 days after the workflow completes or is
        cancelled (Requirement 4.4).
        """
        await self._set_retention_ttl(workflow_id, self.RETENTION_DAYS)
        await self._clear_redis_context(workflow_id)

    async def _set_retention_ttl(self, workflow_id: str, days: int) -> None:
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE workflow_context
                   SET expires_at = NOW() + ($2 || ' days')::interval
                 WHERE workflow_id = $1::uuid
                """,
                workflow_id,
                str(days),
            )

    async def _clear_redis_context(self, workflow_id: str) -> None:
        keys = [
            CONTEXT_KEY.format(workflow_id=workflow_id, step_id=step_id)
            for step_id in await self._indexed_step_ids(workflow_id)
        ]
        search_index = SEARCH_INDEX_KEY.format(workflow_id=workflow_id)
        keys += [
            SEARCH_KEY.format(
                workflow_id=workflow_id,
                query_hash=h.decode() if isinstance(h, bytes) else h,
            )
            for h in await self.redis.smembers(search_index)
        ]
        await self.redis.delete(
            *keys, CONTEXT_INDEX_KEY.format(workflow_id=workflow_id), search_index
        )

    # ------------------------------------------------------------------ #
    # Search result cache (Requirement 6.5)
    # ------------------------------------------------------------------ #
    async def get_cached_search(self, workflow_id: str, query_hash: str) -> Any | None:
        """A search result already fetched within this workflow, or None."""
        raw = await self.redis.get(
            SEARCH_KEY.format(workflow_id=workflow_id, query_hash=query_hash)
        )
        return deserialize(raw) if raw is not None else None

    async def cache_search_result(
        self, workflow_id: str, query_hash: str, result: Any
    ) -> None:
        """Cache a search result for the rest of the workflow.

        Kept apart from the agent-output entries, so cached results do not count
        against the 128,000-token context; cleared with the context on completion.
        """
        await self.redis.set(
            SEARCH_KEY.format(workflow_id=workflow_id, query_hash=query_hash),
            serialize(result),
        )
        await self.redis.sadd(SEARCH_INDEX_KEY.format(workflow_id=workflow_id), query_hash)

    async def purge_expired(self) -> int:
        """Delete context whose retention deadline has passed.

        Requirement 4.4 calls for automatic deletion after the retention window; this
        is the sweep that performs it. Returns the number of rows removed.
        """
        async with self.pg_pool.acquire() as conn:
            result = await conn.execute(
                """
                DELETE FROM workflow_context
                 WHERE expires_at IS NOT NULL AND expires_at <= NOW()
                """
            )
        # asyncpg returns a command tag such as "DELETE 3".
        return int(result.split()[-1]) if result else 0
