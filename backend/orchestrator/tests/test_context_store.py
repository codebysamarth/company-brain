"""Phase 4 verification: the Context Store (Requirement 4, Properties 12-13).

Storage tests run against the real Redis and PostgreSQL instances; the token-accounting
tests are pure logic and need no datastore.
"""
import uuid

import pytest
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st

from orchestrator.context import SUMMARY_MARKER, ContextStore, deserialize, serialize

# PostgreSQL jsonb cannot hold NUL or surrogate code points, so generated text
# excludes control characters - this mirrors what can actually be persisted.
SAFE_TEXT = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Cc")), max_size=30
)

# --------------------------------------------------------------------------- #
# Serialization and token accounting (no datastore needed)
# --------------------------------------------------------------------------- #
@given(
    value=st.dictionaries(
        st.text(min_size=1, max_size=20),
        st.one_of(
            st.text(max_size=50),
            # Agent outputs travel as JSON, so integers stay in the 64-bit range.
            st.integers(min_value=-(2**63), max_value=2**63 - 1),
            st.booleans(),
            st.none(),
        ),
        max_size=8,
    )
)
@hyp_settings(max_examples=50, deadline=None)
def test_serialize_round_trip(value: dict) -> None:
    assert deserialize(serialize(value)) == value


def test_spec_constants_match_requirements() -> None:
    """128,000-token ceiling and 30-day retention (Requirements 4.3, 4.4)."""
    assert ContextStore.MAX_TOKENS == 128_000
    assert ContextStore.RETENTION_DAYS == 30
    assert ContextStore.SUMMARIZE_AT == 0.9


def test_step_id_is_parsed_from_the_documented_key_shape() -> None:
    assert ContextStore._step_id_from_key(b"ctx:wf-1:research") == "research"
    assert ContextStore._step_id_from_key("ctx:wf-1:analysis") == "analysis"


class _TokenOnlyStore(ContextStore):
    """ContextStore with the tokenizer only - no datastore connections."""

    def __init__(self) -> None:  # noqa: D107 - test helper
        import tiktoken

        self.tokenizer = tiktoken.get_encoding("cl100k_base")


@pytest.fixture(scope="module")
def token_store() -> _TokenOnlyStore:
    return _TokenOnlyStore()


def test_count_tokens_grows_with_content(token_store: _TokenOnlyStore) -> None:
    small = token_store._count_tokens({"a": "x"})
    large = token_store._count_tokens({"a": "x" * 5_000})
    assert 0 < small < large


def test_summarize_entry_is_deterministic_and_bounded(
    token_store: _TokenOnlyStore,
) -> None:
    entry = {"finding": "y" * 10_000}

    first = token_store._summarize_entry(entry)
    second = token_store._summarize_entry(entry)

    assert first == second                      # deterministic
    assert first["summarized"] is True
    assert first["summary"].endswith(SUMMARY_MARKER)
    assert token_store._count_tokens(first) < token_store._count_tokens(entry)


def test_summarize_entry_leaves_small_entries_intact(
    token_store: _TokenOnlyStore,
) -> None:
    summary = token_store._summarize_entry({"finding": "short"})
    assert SUMMARY_MARKER not in summary["summary"]


def test_summarized_entries_are_recognised(token_store: _TokenOnlyStore) -> None:
    assert token_store._is_summarized(token_store._summarize_entry({"a": "b"})) is True
    assert token_store._is_summarized({"a": "b"}) is False


# --------------------------------------------------------------------------- #
# Property 12 - round-trip with composite key
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_property_12_round_trip_by_workflow_and_step(store, workflow_id) -> None:
    """A stored output is retrievable by workflow id, keyed by its step id."""
    output = {"findings": ["a", "b"], "count": 2, "ok": True}

    await store.store_agent_output(workflow_id, "research", output)
    context = await store.get_context(workflow_id)

    assert context["research"] == output


@pytest.mark.asyncio
@given(
    step_id=st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Nd")),
        min_size=1,
        max_size=12,
    ),
    output=st.dictionaries(
        SAFE_TEXT.filter(lambda s: len(s) >= 1),
        st.one_of(
            SAFE_TEXT,
            st.integers(min_value=-(2**63), max_value=2**63 - 1),
            st.booleans(),
        ),
        min_size=1,
        max_size=5,
    ),
)
@hyp_settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_property_12_round_trip_for_arbitrary_entries(
    store, workflow_id, step_id: str, output: dict
) -> None:
    await store.store_agent_output(workflow_id, step_id, output)
    context = await store.get_context(workflow_id)

    assert step_id in context
    assert context[step_id] == output


@pytest.mark.asyncio
async def test_multiple_steps_are_kept_separate(store, workflow_id) -> None:
    await store.store_agent_output(workflow_id, "research", {"n": 1})
    await store.store_agent_output(workflow_id, "analysis", {"n": 2})
    await store.store_agent_output(workflow_id, "document_generation", {"n": 3})

    context = await store.get_context(workflow_id)

    assert context == {
        "research": {"n": 1},
        "analysis": {"n": 2},
        "document_generation": {"n": 3},
    }


@pytest.mark.asyncio
async def test_reads_use_the_per_workflow_step_index(
    store, workflow_id, redis_client
) -> None:
    """Each write records its step id in the workflow's index SET, which reads use."""
    await store.store_agent_output(workflow_id, "research", {"n": 1})
    await store.store_agent_output(workflow_id, "analysis", {"n": 2})
    await store.store_agent_output(workflow_id, "research", {"n": 3})  # no duplicate

    members = await redis_client.smembers(f"ctxkeys:{workflow_id}")
    assert {m.decode() for m in members} == {"research", "analysis"}

    # A ctx key outside the index is not part of the workflow's context.
    await redis_client.set(f"ctx:{workflow_id}:stray", serialize({"x": 1}))
    assert set(await store.get_context(workflow_id)) == {"research", "analysis"}


@pytest.mark.asyncio
async def test_restoring_the_same_step_updates_it(store, workflow_id, pg_pool) -> None:
    """UNIQUE(workflow_id, step_id) makes a repeat write an update, not a duplicate."""
    await store.store_agent_output(workflow_id, "research", {"v": 1})
    await store.store_agent_output(workflow_id, "research", {"v": 2})

    context = await store.get_context(workflow_id)
    assert context["research"] == {"v": 2}

    async with pg_pool.acquire() as conn:
        rows = await conn.fetchval(
            "SELECT count(*) FROM workflow_context WHERE workflow_id = $1::uuid",
            workflow_id,
        )
    assert rows == 1


@pytest.mark.asyncio
async def test_context_of_unknown_workflow_is_empty(store) -> None:
    assert await store.get_context(str(uuid.uuid4())) == {}


@pytest.mark.asyncio
async def test_context_is_isolated_between_workflows(
    store, workflow_id, pg_pool, redis_client
) -> None:
    other = str(uuid.uuid4())
    async with pg_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO workflow_instances
                (workflow_id, workflow_type, workflow_version, status,
                 state_data, input_parameters)
            VALUES ($1::uuid, 'invoice_verification', '1.0.0', 'running',
                    '{}'::jsonb, '{}'::jsonb)
            """,
            other,
        )
    try:
        await store.store_agent_output(workflow_id, "research", {"who": "first"})
        await store.store_agent_output(other, "research", {"who": "second"})

        assert (await store.get_context(workflow_id))["research"] == {"who": "first"}
        assert (await store.get_context(other))["research"] == {"who": "second"}
    finally:
        keys = [k async for k in redis_client.scan_iter(match=f"ctx:{other}:*")]
        await redis_client.delete(*keys, f"ctxkeys:{other}")
        async with pg_pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM workflow_context WHERE workflow_id = $1::uuid", other
            )
            await conn.execute(
                "DELETE FROM workflow_instances WHERE workflow_id = $1::uuid", other
            )


# --------------------------------------------------------------------------- #
# Durability - PostgreSQL mirrors Redis
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_entries_are_persisted_to_postgres(store, workflow_id, pg_pool) -> None:
    await store.store_agent_output(workflow_id, "research", {"finding": "value"})

    async with pg_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT step_id, data, token_count, expires_at
              FROM workflow_context
             WHERE workflow_id = $1::uuid AND step_id = 'research'
            """,
            workflow_id,
        )

    assert row["step_id"] == "research"
    assert deserialize(row["data"]) == {"finding": "value"}
    assert row["token_count"] > 0
    # Retention only starts when the workflow finishes.
    assert row["expires_at"] is None


# --------------------------------------------------------------------------- #
# Property 13 - the 128,000-token ceiling
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_property_13_context_never_exceeds_the_token_ceiling(
    store, workflow_id
) -> None:
    """Storing far more than the ceiling still leaves the context inside it."""
    # ~40k tokens per entry, eight entries: well past 128,000 without summarisation.
    payload = {"text": "lorem ipsum dolor sit amet " * 6_000}
    for i in range(8):
        await store.store_agent_output(workflow_id, f"step{i}", payload)

    context = await store.get_context(workflow_id)

    assert store._count_tokens(context) <= ContextStore.MAX_TOKENS
    assert len(context) == 8  # entries are compressed, never dropped


@pytest.mark.asyncio
async def test_older_entries_are_summarized_before_newer_ones(
    store, workflow_id
) -> None:
    big = {"text": "alpha beta gamma delta " * 7_000}
    for i in range(6):
        await store.store_agent_output(workflow_id, f"step{i}", big)

    context = await store.get_context(workflow_id)
    summarized = [s for s, e in context.items() if store._is_summarized(e)]

    assert summarized, "expected older entries to be summarized"
    # The oldest entry is always among those compressed first.
    assert "step0" in summarized
    assert store._count_tokens(context) <= ContextStore.MAX_TOKENS


@pytest.mark.asyncio
async def test_small_contexts_are_left_untouched(store, workflow_id) -> None:
    await store.store_agent_output(workflow_id, "research", {"finding": "small"})

    context = await store.get_context(workflow_id)

    assert context["research"] == {"finding": "small"}
    assert not store._is_summarized(context["research"])


@pytest.mark.asyncio
async def test_summarization_is_mirrored_into_postgres(store, workflow_id, pg_pool) -> None:
    big = {"text": "delta epsilon zeta " * 8_000}
    for i in range(6):
        await store.store_agent_output(workflow_id, f"step{i}", big)

    async with pg_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT step_id, data FROM workflow_context
             WHERE workflow_id = $1::uuid ORDER BY step_id
            """,
            workflow_id,
        )

    stored = {r["step_id"]: deserialize(r["data"]) for r in rows}
    context = await store.get_context(workflow_id)
    # Whatever Redis reports is what the durable store holds.
    assert stored == context


# --------------------------------------------------------------------------- #
# Requirement 4.4 - completion, retention and purge
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_mark_complete_sets_retention_and_clears_redis(
    store, workflow_id, pg_pool, redis_client
) -> None:
    await store.store_agent_output(workflow_id, "research", {"v": 1})
    await store.store_agent_output(workflow_id, "analysis", {"v": 2})

    await store.mark_workflow_complete(workflow_id)

    # Redis is cleared, index included...
    remaining = [k async for k in redis_client.scan_iter(match=f"ctx:{workflow_id}:*")]
    assert remaining == []
    assert not await redis_client.exists(f"ctxkeys:{workflow_id}")
    assert await store.get_context(workflow_id) == {}

    # ...but PostgreSQL retains the data with a deadline about 30 days out.
    async with pg_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT expires_at,
                   EXTRACT(EPOCH FROM (expires_at - NOW())) / 86400 AS days_left
              FROM workflow_context
             WHERE workflow_id = $1::uuid
            """,
            workflow_id,
        )

    assert len(rows) == 2
    for row in rows:
        assert row["expires_at"] is not None
        assert 29.9 < float(row["days_left"]) <= 30.0


@pytest.mark.asyncio
async def test_purge_removes_only_expired_context(store, workflow_id, pg_pool) -> None:
    await store.store_agent_output(workflow_id, "old", {"v": 1})
    await store.store_agent_output(workflow_id, "current", {"v": 2})

    # Backdate one entry past its retention deadline.
    async with pg_pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE workflow_context SET expires_at = NOW() - INTERVAL '1 day'
             WHERE workflow_id = $1::uuid AND step_id = 'old'
            """,
            workflow_id,
        )

    removed = await store.purge_expired()

    async with pg_pool.acquire() as conn:
        remaining = await conn.fetch(
            "SELECT step_id FROM workflow_context WHERE workflow_id = $1::uuid",
            workflow_id,
        )

    assert removed >= 1
    assert [r["step_id"] for r in remaining] == ["current"]


# --------------------------------------------------------------------------- #
# Requirement 4.5 - read latency
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_context_reads_are_within_the_latency_budget(store, workflow_id) -> None:
    """Requirement 4.5: reads by workflow id complete in under 50 ms."""
    import time

    for i in range(10):
        await store.store_agent_output(workflow_id, f"step{i}", {"i": i, "text": "x" * 200})

    # Measure a warm read, which is what the orchestrator does between agents.
    await store.get_context(workflow_id)
    start = time.perf_counter()
    context = await store.get_context(workflow_id)
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert len(context) == 10
    assert elapsed_ms < 50, f"context read took {elapsed_ms:.1f}ms"
