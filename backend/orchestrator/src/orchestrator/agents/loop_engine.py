"""Agent Loop Engine (Phase 5).

The bounded, deterministic cycle every specialized agent runs inside (Requirement 5):
at most ten reasoning-action iterations, a fixed six-step sequence per iteration,
termination on repetition, a role-constrained system prompt, and a log of every
iteration.

The engine owns the loop and the step ordering; the agent supplies the reasoning and
the decision. That division is what allows the iteration bound, the cycle check and the
step order to be enforced and observed rather than left to each agent.

The design document calls ``_execute_iteration`` without defining it, and its sample
code returns on cycle detection before logging that iteration. Requirement 5.5 says
each iteration is logged, so every iteration that executes is logged here, including
the one that triggers cycle detection.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Protocol

import tiktoken

from orchestrator.config import settings
from orchestrator.models.agent import (
    AgentExecutionStatus,
    AgentLoopStep,
    AgentOutput,
    AgentRole,
    IterationLog,
    TaskPayload,
)
from orchestrator.models.events import MonitoringEvent, MonitoringEventType
from orchestrator.models.tool import ToolError

# Recorded when an agent names no tool: step 3 of the documented sequence is
# "select tool or respond", so responding is the other branch.
ACTION_RESPOND = "respond"
# Recorded when an agent supplies no reasoning, so a log entry is never empty.
NO_REASONING = "(no reasoning recorded)"

# The fixed sequence of Requirement 5.3, in order.
STEP_SEQUENCE: tuple[AgentLoopStep, ...] = (
    AgentLoopStep.RECEIVE_INPUT,
    AgentLoopStep.REASON,
    AgentLoopStep.SELECT_ACTION,
    AgentLoopStep.EXECUTE_TOOL,
    AgentLoopStep.EVALUATE_RESULT,
    AgentLoopStep.DECIDE,
)


@lru_cache(maxsize=1)
def _encoding():
    # The Context Store's encoding, so token counts agree across the system.
    return tiktoken.get_encoding("cl100k_base")


def _count_tokens(output: AgentOutput) -> int:
    """Tokens of what the agent produced in one iteration: reasoning, action, result.

    Agents are deterministic stubs with no model behind them, so this measures their
    output rather than a model's prompt and completion usage.
    """
    # Rendered with the standard library, which accepts any value, so counting can never
    # be the reason an agent run fails.
    text = f"{output.reasoning}\n{output.action}\n" + json.dumps(
        output.result, sort_keys=True, default=str, ensure_ascii=False
    )
    return len(_encoding().encode(text))


def _or_default(value: str | None, default: str) -> str:
    """Fall back to a default when a value is missing or only whitespace.

    Property 18 requires log fields to be non-empty, and a blank string is empty in
    substance even though Python treats it as truthy.
    """
    return value.strip() if value and value.strip() else default


class SpecializedAgent(Protocol):
    """An autonomous unit with a defined role, executed by the loop engine."""

    role: AgentRole
    max_iterations: int
    available_tools: list[str]

    async def execute(self, task_payload: TaskPayload) -> AgentOutput:
        """Produce one iteration's reasoning, chosen action and result."""
        ...


class AgentLoopEngine:
    """Runs an agent through a bounded, deterministic loop."""

    MAX_ITERATIONS = settings.agent_loop_max_iterations  # 10 (Requirement 5.1)

    def __init__(self, tool_registry=None, pg_pool=None, event_emitter=None) -> None:
        self.tool_registry = tool_registry
        self.pg_pool = pg_pool
        # Receives the tool_invoked / tool_result_received events (Requirement 8.3).
        self.event_emitter = event_emitter

    # ------------------------------------------------------------------ #
    # The loop
    # ------------------------------------------------------------------ #
    async def run(
        self,
        agent: SpecializedAgent,
        task_payload: TaskPayload,
        system_prompt: str | None = None,
    ) -> AgentOutput:
        """Execute the agent loop.

        Terminates on the agent's own decision, on repetition, or on exhausting the
        iteration budget - whichever comes first.
        """
        if system_prompt is None:
            system_prompt = self._build_system_prompt(agent)

        previous_output: AgentOutput | None = None
        iteration_logs: list[IterationLog] = []
        # Execution metrics accumulated over the iterations (Requirement 10.4).
        usage = {"token_usage": 0, "tool_call_count": 0}

        for iteration in range(self.MAX_ITERATIONS):
            output, _steps = await self._execute_iteration(
                agent, task_payload, system_prompt
            )
            usage["token_usage"] += output.token_usage
            usage["tool_call_count"] += output.tool_call_count

            # Requirement 5.5 logs each iteration, so the log is written before any
            # termination check - including the iteration that detects a cycle.
            log = self._build_iteration_log(iteration, task_payload, output)
            iteration_logs.append(log)
            await self._persist_iteration_log(task_payload, agent, log)

            # Cycle detection (Requirement 5.2).
            if previous_output is not None and self._is_repeat(output, previous_output):
                return AgentOutput(
                    status=AgentExecutionStatus.CYCLE_DETECTED,
                    result=output.result,
                    iterations=iteration + 1,
                    reasoning=output.reasoning,
                    action=output.action,
                    **usage,
                )

            if output.should_terminate:
                return AgentOutput(
                    status=AgentExecutionStatus.COMPLETED,
                    result=output.result,
                    iterations=iteration + 1,
                    reasoning=output.reasoning,
                    action=output.action,
                    **usage,
                )

            previous_output = output

        # Budget exhausted without the agent terminating (Requirement 5.1).
        return AgentOutput(
            status=AgentExecutionStatus.TIMEOUT,
            result=previous_output.result if previous_output else {},
            iterations=self.MAX_ITERATIONS,
            reasoning=previous_output.reasoning if previous_output else "",
            action=previous_output.action if previous_output else "",
            **usage,
        )

    async def _execute_iteration(
        self,
        agent: SpecializedAgent,
        task_payload: TaskPayload,
        system_prompt: str,
    ) -> tuple[AgentOutput, list[AgentLoopStep]]:
        """Run one iteration through the fixed six-step sequence.

        Every step is visited in order and recorded, so the ordering invariant is
        observable rather than implicit (Property 16). Steps are awaited one after
        another - never scheduled concurrently - because concurrency would make the
        order unobservable.
        """
        steps: list[AgentLoopStep] = []

        # 1. receive input
        steps.append(AgentLoopStep.RECEIVE_INPUT)
        payload = task_payload

        # 2. reason, and 3. select tool or respond - both come from the agent's
        # decision for this iteration.
        steps.append(AgentLoopStep.REASON)
        output = await agent.execute(payload)

        steps.append(AgentLoopStep.SELECT_ACTION)
        action = _or_default(output.action, ACTION_RESPOND)

        # 4. execute tool - a no-op on the "respond" branch, but always visited.
        steps.append(AgentLoopStep.EXECUTE_TOOL)
        tool_result = await self._maybe_invoke_tool(agent, action, output, payload)

        # 5. evaluate result
        steps.append(AgentLoopStep.EVALUATE_RESULT)
        result = dict(output.result)
        if tool_result is not None:
            result["tool_result"] = tool_result

        # 6. decide continue or terminate
        steps.append(AgentLoopStep.DECIDE)
        resolved = AgentOutput(
            status=output.status,
            result=result,
            iterations=output.iterations,
            reasoning=_or_default(output.reasoning, NO_REASONING),
            action=action,
            should_terminate=output.should_terminate,
            token_usage=_count_tokens(output),
            tool_call_count=0 if tool_result is None else 1,
        )
        return resolved, steps

    async def _maybe_invoke_tool(
        self,
        agent: SpecializedAgent,
        action: str,
        output: AgentOutput,
        task_payload: TaskPayload,
    ) -> Any | None:
        """Invoke the selected tool when the action names one the agent may use.

        The tool is told which workflow and step it serves, with the context routed
        to the agent - what the Search tool needs to cache per workflow and to send
        a context summary with each query (Requirements 6.4, 6.5).

        Returns None on the "respond" branch, or when no registry is wired in.
        """
        if action == ACTION_RESPOND or self.tool_registry is None:
            return None
        if action not in (agent.available_tools or []):
            return None
        if self.tool_registry.get(action) is None:
            return None

        tool_input = output.result.get("tool_input", {})
        event = {
            "tool_name": action,
            "agent_role": agent.role.value if hasattr(agent.role, "value") else str(agent.role),
            "step_id": task_payload.step_id,
        }
        await self._emit(MonitoringEventType.TOOL_INVOKED, task_payload, event)
        invocation = await self.tool_registry.invoke(
            action,
            tool_input,
            tool_context={
                "workflow_id": task_payload.workflow_id,
                "step_id": task_payload.step_id,
                "context": task_payload.context,
            },
        )
        failed = isinstance(invocation, ToolError)
        await self._emit(
            MonitoringEventType.TOOL_RESULT_RECEIVED,
            task_payload,
            {**event, "success": not failed,
             **({"error_type": invocation.error_type} if failed else {})},
        )
        # A ToolError is a structured result the agent evaluates on the next
        # iteration, not an exception (Requirement 3.3).
        return (
            invocation.model_dump()
            if hasattr(invocation, "model_dump")
            else invocation
        )

    async def _emit(
        self, event_type: MonitoringEventType, task_payload: TaskPayload, payload: dict
    ) -> None:
        if self.event_emitter is None:
            return
        await self.event_emitter.emit(
            MonitoringEvent(
                event_type=event_type,
                workflow_id=task_payload.workflow_id,
                payload=payload,
            )
        )

    # ------------------------------------------------------------------ #
    # Cycle detection
    # ------------------------------------------------------------------ #
    @staticmethod
    def _is_repeat(current: AgentOutput, previous: AgentOutput) -> bool:
        """Whether an iteration produced the same output as the one before it.

        Compares what the agent produced - its reasoning, chosen action and result -
        and ignores loop bookkeeping such as the iteration counter.
        """
        return (
            current.result == previous.result
            and current.action == previous.action
            and current.reasoning == previous.reasoning
        )

    # ------------------------------------------------------------------ #
    # System prompt (Requirement 5.4)
    # ------------------------------------------------------------------ #
    def _build_system_prompt(self, agent: SpecializedAgent) -> str:
        """Build a prompt constraining the agent to its role and its own tools.

        Only this agent's tools are named; no other role or its tools appear
        (Property 17).
        """
        role_value = agent.role.value if hasattr(agent.role, "value") else str(agent.role)
        lines = [
            f"You are the {role_value} agent.",
            f"Your role is limited to {role_value} tasks; do not act outside it.",
        ]

        tools = list(agent.available_tools or [])
        if tools:
            lines.append("Tools available to you:")
            for name in tools:
                description = self._tool_description(name)
                lines.append(f"- {name}: {description}" if description else f"- {name}")
        else:
            lines.append("You have no tools available; respond directly.")

        lines.append(
            f"Use at most {self.MAX_ITERATIONS} reasoning-action iterations, "
            "then stop."
        )
        return "\n".join(lines)

    def _tool_description(self, tool_name: str) -> str | None:
        if self.tool_registry is None:
            return None
        tool = self.tool_registry.get(tool_name)
        return tool.description if tool is not None else None

    # ------------------------------------------------------------------ #
    # Iteration logging (Requirement 5.5)
    # ------------------------------------------------------------------ #
    @staticmethod
    def _build_iteration_log(
        iteration: int, task_payload: TaskPayload, output: AgentOutput
    ) -> IterationLog:
        """Build the log entry for one iteration.

        All four content fields are populated; placeholders stand in when an agent
        supplies nothing, so an entry is never empty (Property 18).
        """
        return IterationLog(
            iteration=iteration,
            input=task_payload.model_dump(mode="json"),
            reasoning_trace=_or_default(output.reasoning, NO_REASONING),
            selected_action=_or_default(output.action, ACTION_RESPOND),
            output=output.result,
        )

    async def _persist_iteration_log(
        self, task_payload: TaskPayload, agent: SpecializedAgent, log: IterationLog
    ) -> None:
        """Write the entry to agent_loop_logs when a database pool is available."""
        if self.pg_pool is None:
            return

        import orjson

        role_value = agent.role.value if hasattr(agent.role, "value") else str(agent.role)
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO agent_loop_logs
                    (workflow_id, agent_role, iteration, input_data,
                     reasoning_trace, selected_action, output_data)
                VALUES ($1::uuid, $2, $3, $4::jsonb, $5, $6, $7::jsonb)
                """,
                task_payload.workflow_id,
                role_value,
                log.iteration,
                orjson.dumps(log.input).decode(),
                log.reasoning_trace,
                log.selected_action,
                orjson.dumps(log.output).decode(),
            )
