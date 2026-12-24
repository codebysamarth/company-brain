"""Bottleneck detection (Phase 11, Requirement 10).

Every specialized-agent invocation is recorded. One that takes longer than the 95th
percentile of earlier runs of the same agent role and task type is a bottleneck: a
``bottleneck_detected`` event goes out on the monitoring stream. When a role is a
bottleneck three times in a row, its task time limit is raised by exactly 50%.

Points where the design document's own parts disagree, resolved here:

* Property 34 names the event's four fields ``agent_role``, ``task_type``,
  ``observed_duration`` and ``threshold``; the design sample writes the last two with an
  ``_ms`` suffix. The property is followed; both values are in milliseconds.
* Requirement 10.5 says "more than 3 consecutive invocations"; the design sample and
  Property 35 act at 3. The design and property are followed.
* Requirement 10.5 allows rerouting to an alternate agent instance *or* raising the time
  limit. Each role has a single agent instance, so the time limit is raised.
"""
from __future__ import annotations

from orchestrator.config import settings
from orchestrator.models.events import MonitoringEvent, MonitoringEventType


class BottleneckDetector:
    CONSECUTIVE_THRESHOLD = settings.bottleneck_consecutive_threshold  # 3
    TIMEOUT_INCREASE_FACTOR = settings.bottleneck_timeout_increase_factor  # 1.5

    def __init__(self, metrics_store, event_emitter=None) -> None:
        self.metrics_store = metrics_store
        self.event_emitter = event_emitter
        self.consecutive_bottlenecks: dict[str, int] = {}  # agent_role -> count
        self.timeout_factors: dict[str, float] = {}  # agent_role -> multiplier

    async def record_execution(
        self,
        workflow_id: str,
        agent_role: str,
        task_type: str,
        duration_ms: float,
        token_usage: int,
        tool_call_count: int,
    ) -> bool:
        """Record an invocation's metrics; return whether it was a bottleneck.

        The threshold is taken from the runs before this one - its history - and the run
        is stored afterwards, so it is never compared against itself.
        """
        threshold = await self.metrics_store.get_percentile(agent_role, task_type, 95)
        await self.metrics_store.store(
            workflow_id=workflow_id,
            agent_role=agent_role,
            task_type=task_type,
            duration_ms=duration_ms,
            token_usage=token_usage,
            tool_call_count=tool_call_count,
        )

        if threshold is not None and duration_ms > threshold:
            await self._handle_bottleneck(
                workflow_id, agent_role, task_type, duration_ms, threshold
            )
            return True
        # Any run inside the threshold ends a streak.
        self.consecutive_bottlenecks[agent_role] = 0
        return False

    async def _handle_bottleneck(
        self,
        workflow_id: str,
        agent_role: str,
        task_type: str,
        duration: float,
        threshold: float,
    ) -> None:
        """Emit the bottleneck event and respond to a persistent bottleneck."""
        self.consecutive_bottlenecks[agent_role] = (
            self.consecutive_bottlenecks.get(agent_role, 0) + 1
        )

        if self.event_emitter is not None:
            await self.event_emitter.emit(
                MonitoringEvent(
                    event_type=MonitoringEventType.BOTTLENECK_DETECTED,
                    workflow_id=workflow_id,
                    payload={
                        "agent_role": agent_role,
                        "task_type": task_type,
                        "observed_duration": duration,
                        "threshold": threshold,
                    },
                )
            )

        if self.consecutive_bottlenecks[agent_role] >= self.CONSECUTIVE_THRESHOLD:
            await self._apply_adaptive_response(agent_role)

    async def _apply_adaptive_response(self, agent_role: str) -> None:
        """Raise the role's task time limit by exactly 50% and start counting afresh."""
        self.timeout_factors[agent_role] = (
            self.timeout_factors.get(agent_role, 1.0) * self.TIMEOUT_INCREASE_FACTOR
        )
        self.consecutive_bottlenecks[agent_role] = 0

    def timeout_for(self, agent_role: str, base_seconds: float) -> float:
        """The task time limit for a role, after any adaptive increases."""
        return base_seconds * self.timeout_factors.get(agent_role, 1.0)
