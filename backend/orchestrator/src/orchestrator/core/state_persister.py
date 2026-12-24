"""Workflow state persistence (Phase 6).

Workflow state is written to PostgreSQL at every transition so a workflow can be
resumed after a restart (Requirement 2.2). Retrieving a persisted state by workflow id
returns what was written (Property 6).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import orjson

from orchestrator.models.workflow import WorkflowListFilter, WorkflowState


class StatePersister:
    """Reads and writes WorkflowState rows in ``workflow_instances``."""

    def __init__(self, pg_pool=None) -> None:
        self.pg_pool = pg_pool

    async def create(self, state: WorkflowState, input_parameters: dict) -> None:
        """Insert the initial row for a new workflow instance."""
        if self.pg_pool is None:
            return
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO workflow_instances
                    (workflow_id, workflow_type, workflow_version, status,
                     current_node, state_data, input_parameters, created_at, updated_at)
                VALUES ($1::uuid, $2, $3, $4, $5, $6::jsonb, $7::jsonb, $8, $9)
                """,
                state["workflow_id"],
                state["workflow_type"],
                state["workflow_version"],
                state["status"],
                state["current_node"] or None,
                orjson.dumps(state).decode(),
                orjson.dumps(input_parameters).decode(),
                # The state's own timestamps, so the row and the state agree.
                datetime.fromisoformat(state["created_at"]),
                datetime.fromisoformat(state["updated_at"]),
            )

    async def save(self, state: WorkflowState) -> None:
        """Persist the current state of an existing instance.

        A cancelled instance is never overwritten: cancellation is final (Property 24),
        even against a run that was still holding an older copy of the state.
        """
        if self.pg_pool is None:
            return
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE workflow_instances
                   SET status = $2,
                       current_node = $3,
                       state_data = $4::jsonb,
                       updated_at = NOW()
                 WHERE workflow_id = $1::uuid AND status <> 'cancelled'
                """,
                state["workflow_id"],
                state["status"],
                state["current_node"] or None,
                orjson.dumps(state).decode(),
            )

    async def load(self, workflow_id: str) -> WorkflowState | None:
        """Return the persisted state for a workflow instance, or None."""
        if self.pg_pool is None:
            return None
        async with self.pg_pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT state_data FROM workflow_instances WHERE workflow_id = $1::uuid",
                workflow_id,
            )
        if row is None:
            return None
        return orjson.loads(row["state_data"])

    async def record_definition(self, definition) -> None:
        """Store a deployed workflow definition under its type and version (Req 2.5).

        Idempotent: a version already recorded is left as it is, so the stored history
        of every deployed version is kept.
        """
        if self.pg_pool is None:
            return
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO workflow_definitions
                    (workflow_type, version, graph_definition,
                     required_agent_roles, output_schema)
                VALUES ($1, $2, $3::jsonb, $4, $5::jsonb)
                ON CONFLICT (workflow_type, version) DO NOTHING
                """,
                definition.workflow_type,
                definition.version,
                orjson.dumps(definition.graph.to_dict()).decode(),
                list(definition.required_agent_roles),
                orjson.dumps(definition.output_schema).decode(),
            )

    async def load_input_parameters(self, workflow_id: str) -> dict | None:
        """The parameters an instance was created with, or None if it does not exist."""
        if self.pg_pool is None:
            return None
        async with self.pg_pool.acquire() as conn:
            raw = await conn.fetchval(
                "SELECT input_parameters FROM workflow_instances WHERE workflow_id = $1::uuid",
                workflow_id,
            )
        return orjson.loads(raw) if raw is not None else None

    async def list_workflows(
        self, filters: WorkflowListFilter, limit: int = 100, offset: int = 0
    ) -> list[dict[str, Any]]:
        """Instances matching every given filter, newest first (Requirement 7.6).

        Filtering happens in one parameterised query over the indexed status, type and
        creation-date columns.
        """
        if self.pg_pool is None:
            return []
        conditions: list[str] = []
        args: list[Any] = []
        for column, op, value in (
            ("status", "=", filters.status and filters.status.value),
            ("workflow_type", "=", filters.workflow_type and filters.workflow_type.value),
            ("created_at", ">=", filters.created_after),
            ("created_at", "<=", filters.created_before),
        ):
            if value is not None:
                args.append(value)
                conditions.append(f"{column} {op} ${len(args)}")
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        args += [limit, offset]
        async with self.pg_pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT workflow_id::text AS workflow_id, workflow_type, status, created_at
                  FROM workflow_instances
                  {where}
                 ORDER BY created_at DESC, workflow_id
                 LIMIT ${len(args) - 1} OFFSET ${len(args)}
                """,
                *args,
            )
        return [dict(row) for row in rows]

    async def save_output_document(
        self, workflow_id: str, document: dict[str, Any]
    ) -> None:
        """Record the structured document a completed workflow produced."""
        if self.pg_pool is None:
            return
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE workflow_instances
                   SET output_document = $2::jsonb, updated_at = NOW()
                 WHERE workflow_id = $1::uuid
                """,
                workflow_id,
                orjson.dumps(document).decode(),
            )
