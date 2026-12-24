"""Execution metrics store (Phase 11, Requirement 10.4).

One row per specialized-agent invocation in ``execution_metrics``: how long it took, how
many tokens it used and how many tools it called. Because the history lives in
PostgreSQL, the 95th-percentile threshold that bottleneck detection compares against
survives a restart.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from orchestrator.config import settings


class MetricsStore:
    """Persists per-invocation metrics and answers percentile queries over them."""

    def __init__(self, pg_pool, min_samples: int | None = None) -> None:
        self.pg_pool = pg_pool
        # Too few runs make a percentile meaningless; below this no threshold exists.
        self.min_samples = (
            min_samples if min_samples is not None else settings.bottleneck_min_samples
        )

    async def store(
        self,
        workflow_id: str,
        agent_role: str,
        task_type: str,
        duration_ms: float,
        token_usage: int,
        tool_call_count: int,
    ) -> None:
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO execution_metrics
                    (workflow_id, agent_role, task_type, duration_ms,
                     token_usage, tool_call_count)
                VALUES ($1::uuid, $2, $3, $4, $5, $6)
                """,
                workflow_id,
                agent_role,
                task_type,
                duration_ms,
                token_usage,
                tool_call_count,
            )

    async def get_percentile(
        self, agent_role: str, task_type: str, percentile: float
    ) -> float | None:
        """The given percentile of stored durations for a role and task type.

        None until at least ``min_samples`` runs are stored, so early invocations are
        never flagged against an unstable threshold.
        """
        async with self.pg_pool.acquire() as conn:
            durations = [
                row["duration_ms"]
                for row in await conn.fetch(
                    """
                    SELECT duration_ms FROM execution_metrics
                     WHERE agent_role = $1 AND task_type = $2
                    """,
                    agent_role,
                    task_type,
                )
            ]
        if len(durations) < self.min_samples:
            return None
        return float(np.percentile(durations, percentile))

    async def get_metrics(self, workflow_id: str, agent_role: str) -> list[dict[str, Any]]:
        """Every stored invocation of a role within a workflow, oldest first."""
        async with self.pg_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT agent_role, task_type, duration_ms, token_usage, tool_call_count
                  FROM execution_metrics
                 WHERE workflow_id = $1::uuid AND agent_role = $2
                 ORDER BY created_at, id
                """,
                workflow_id,
                agent_role,
            )
        return [dict(row) for row in rows]
