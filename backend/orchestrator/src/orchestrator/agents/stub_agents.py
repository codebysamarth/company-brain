"""Deterministic stub agents (Phase 5).

Specialized agents are deterministic stubs rather than live model calls, so an agent is
defined by a fixed script of outputs. The same task always produces the same run, which
is what makes the loop's behaviour reproducible and its properties testable.

These drive the agent loop and orchestrator tests. The business workflows use their
own single-result agents, ``WorkflowStubAgent`` in ``orchestrator.workflows.agents``.
"""
from __future__ import annotations

from orchestrator.models.agent import AgentOutput, AgentRole, TaskPayload


class ScriptedAgent:
    """An agent that returns a fixed sequence of outputs, one per iteration.

    Once the script is exhausted the final output repeats, which is what a stalled
    agent looks like to the loop engine.
    """

    def __init__(
        self,
        role: AgentRole,
        script: list[AgentOutput],
        available_tools: list[str] | None = None,
        max_iterations: int = 10,
    ) -> None:
        if not script:
            raise ValueError("A scripted agent needs at least one output")
        self.role = role
        self.script = script
        self.available_tools = available_tools or []
        self.max_iterations = max_iterations
        self.call_count = 0
        self.seen_payloads: list[TaskPayload] = []

    async def execute(self, task_payload: TaskPayload) -> AgentOutput:
        self.seen_payloads.append(task_payload)
        index = min(self.call_count, len(self.script) - 1)
        self.call_count += 1
        return self.script[index].model_copy(deep=True)


def terminating_agent(
    role: AgentRole = AgentRole.RESEARCH,
    steps: int = 1,
    available_tools: list[str] | None = None,
) -> ScriptedAgent:
    """An agent that works for ``steps`` iterations and then terminates."""
    script = [
        AgentOutput(
            result={"step": i},
            reasoning=f"working through step {i}",
            action="respond",
            should_terminate=(i == steps - 1),
        )
        for i in range(steps)
    ]
    return ScriptedAgent(role, script, available_tools)


def looping_agent(
    role: AgentRole = AgentRole.RESEARCH,
    available_tools: list[str] | None = None,
) -> ScriptedAgent:
    """An agent that repeats itself, so the loop should detect a cycle."""
    repeated = AgentOutput(
        result={"same": "output"},
        reasoning="the same reasoning every time",
        action="respond",
        should_terminate=False,
    )
    return ScriptedAgent(role, [repeated], available_tools)


def never_terminating_agent(
    role: AgentRole = AgentRole.RESEARCH,
    available_tools: list[str] | None = None,
) -> ScriptedAgent:
    """An agent that always produces fresh output and never decides to stop.

    The loop should stop it at the iteration ceiling.
    """
    script = [
        AgentOutput(
            result={"attempt": i},
            reasoning=f"attempt number {i}",
            action="respond",
            should_terminate=False,
        )
        for i in range(50)
    ]
    return ScriptedAgent(role, script, available_tools)


def tool_using_agent(
    tool_name: str,
    role: AgentRole = AgentRole.RESEARCH,
    tool_input: dict | None = None,
) -> ScriptedAgent:
    """An agent that invokes a tool once, then terminates on the next iteration."""
    script = [
        AgentOutput(
            result={"tool_input": tool_input or {}},
            reasoning=f"I should call {tool_name}",
            action=tool_name,
            should_terminate=False,
        ),
        AgentOutput(
            result={"done": True},
            reasoning="I have what I need",
            action="respond",
            should_terminate=True,
        ),
    ]
    return ScriptedAgent(role, script, available_tools=[tool_name])
