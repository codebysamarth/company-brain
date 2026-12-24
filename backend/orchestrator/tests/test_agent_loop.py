"""Phase 5 verification: the Agent Loop Engine (Requirement 5, Properties 14-18).

All five correctness properties are covered by Hypothesis property tests; the remaining
tests pin the specific behaviours the design document calls out. Only the log-persistence
test needs a database.
"""
import pytest
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st

from orchestrator.agents import (
    ACTION_RESPOND,
    NO_REASONING,
    STEP_SEQUENCE,
    AgentLoopEngine,
    ScriptedAgent,
    looping_agent,
    never_terminating_agent,
    terminating_agent,
    tool_using_agent,
)
from orchestrator.models.agent import (
    AgentExecutionStatus,
    AgentLoopStep,
    AgentOutput,
    AgentRole,
    TaskPayload,
)
from orchestrator.models.tool import ToolCategory, ToolDefinition
from orchestrator.tools import ToolRegistry

WORKFLOW_ID = "00000000-0000-0000-0000-000000000001"


def payload(role: AgentRole = AgentRole.RESEARCH) -> TaskPayload:
    return TaskPayload(
        workflow_id=WORKFLOW_ID,
        step_id="research",
        task_type="procurement_justification",
        agent_role=role,
    )


# --------------------------------------------------------------------------- #
# Property 14 - iteration bound
# --------------------------------------------------------------------------- #
def test_engine_uses_the_documented_iteration_ceiling() -> None:
    assert AgentLoopEngine.MAX_ITERATIONS == 10


@pytest.mark.asyncio
async def test_property_14_never_terminating_agent_stops_at_the_ceiling() -> None:
    agent = never_terminating_agent()
    result = await AgentLoopEngine().run(agent, payload())

    assert result.status is AgentExecutionStatus.TIMEOUT
    assert result.iterations == AgentLoopEngine.MAX_ITERATIONS
    assert agent.call_count == AgentLoopEngine.MAX_ITERATIONS


@given(steps=st.integers(min_value=1, max_value=40))
@hyp_settings(max_examples=40, deadline=None)
@pytest.mark.asyncio
async def test_property_14_iterations_never_exceed_the_ceiling(steps: int) -> None:
    """However long an agent wants to run, the loop never exceeds ten iterations."""
    agent = terminating_agent(steps=steps)
    result = await AgentLoopEngine().run(agent, payload())

    assert result.iterations <= AgentLoopEngine.MAX_ITERATIONS
    assert agent.call_count <= AgentLoopEngine.MAX_ITERATIONS
    if steps > AgentLoopEngine.MAX_ITERATIONS:
        assert result.status is AgentExecutionStatus.TIMEOUT


@pytest.mark.asyncio
async def test_agent_that_terminates_reports_completed() -> None:
    agent = terminating_agent(steps=3)
    result = await AgentLoopEngine().run(agent, payload())

    assert result.status is AgentExecutionStatus.COMPLETED
    assert result.iterations == 3
    assert agent.call_count == 3


# --------------------------------------------------------------------------- #
# Property 15 - cycle detection
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_property_15_repeated_output_terminates_with_cycle_detected() -> None:
    agent = looping_agent()
    result = await AgentLoopEngine().run(agent, payload())

    assert result.status is AgentExecutionStatus.CYCLE_DETECTED
    # Detected on the second iteration - the first repeat - and no further calls.
    assert result.iterations == 2
    assert agent.call_count == 2


@given(unique_first=st.integers(min_value=1, max_value=6))
@hyp_settings(max_examples=25, deadline=None)
@pytest.mark.asyncio
async def test_property_15_cycle_detected_at_the_first_repeat(unique_first: int) -> None:
    """After N distinct outputs, a repeat stops the loop on the very next iteration."""
    distinct = [
        AgentOutput(result={"n": i}, reasoning=f"r{i}", action=ACTION_RESPOND)
        for i in range(unique_first)
    ]
    repeated = AgentOutput(
        result={"n": "same"}, reasoning="same", action=ACTION_RESPOND
    )
    agent = ScriptedAgent(AgentRole.RESEARCH, distinct + [repeated, repeated])

    result = await AgentLoopEngine().run(agent, payload())

    if unique_first + 2 <= AgentLoopEngine.MAX_ITERATIONS:
        assert result.status is AgentExecutionStatus.CYCLE_DETECTED
        assert result.iterations == unique_first + 2


@pytest.mark.asyncio
async def test_distinct_outputs_do_not_trigger_cycle_detection() -> None:
    agent = terminating_agent(steps=5)
    result = await AgentLoopEngine().run(agent, payload())
    assert result.status is AgentExecutionStatus.COMPLETED


# --------------------------------------------------------------------------- #
# Property 16 - step ordering invariant
# --------------------------------------------------------------------------- #
def test_step_sequence_matches_the_documented_order() -> None:
    assert list(STEP_SEQUENCE) == [
        AgentLoopStep.RECEIVE_INPUT,
        AgentLoopStep.REASON,
        AgentLoopStep.SELECT_ACTION,
        AgentLoopStep.EXECUTE_TOOL,
        AgentLoopStep.EVALUATE_RESULT,
        AgentLoopStep.DECIDE,
    ]


@given(
    terminate=st.booleans(),
    action=st.sampled_from([ACTION_RESPOND, "search_api", ""]),
)
@hyp_settings(max_examples=30, deadline=None)
@pytest.mark.asyncio
async def test_property_16_every_iteration_follows_the_fixed_sequence(
    terminate: bool, action: str
) -> None:
    """No step is skipped or reordered, whatever the agent chooses to do."""
    agent = ScriptedAgent(
        AgentRole.RESEARCH,
        [AgentOutput(result={"a": 1}, reasoning="r", action=action,
                     should_terminate=terminate)],
        available_tools=["search_api"],
    )
    _output, steps = await AgentLoopEngine()._execute_iteration(
        agent, payload(), "prompt"
    )

    assert steps == list(STEP_SEQUENCE)


@pytest.mark.asyncio
async def test_execute_tool_step_is_visited_even_when_responding() -> None:
    """The 'respond' branch still visits execute_tool - it is a no-op, not a skip."""
    agent = terminating_agent(steps=1)
    _output, steps = await AgentLoopEngine()._execute_iteration(
        agent, payload(), "prompt"
    )
    assert AgentLoopStep.EXECUTE_TOOL in steps
    assert steps == list(STEP_SEQUENCE)


# --------------------------------------------------------------------------- #
# Property 17 - system prompt construction
# --------------------------------------------------------------------------- #
@given(
    role=st.sampled_from(list(AgentRole)),
    tools=st.lists(
        st.sampled_from(["search_api", "db_query", "doc_gen", "external_call"]),
        min_size=0,
        max_size=4,
        unique=True,
    ),
)
@hyp_settings(max_examples=50, deadline=None)
def test_property_17_prompt_names_the_role_and_all_its_tools(
    role: AgentRole, tools: list[str]
) -> None:
    agent = terminating_agent(role=role, available_tools=tools)
    prompt = AgentLoopEngine()._build_system_prompt(agent)

    assert role.value in prompt
    for tool in tools:
        assert tool in prompt


def test_property_17_prompt_excludes_other_agents_tools_and_roles() -> None:
    """A prompt must not leak another agent's role or tools."""
    engine = AgentLoopEngine()
    mine = terminating_agent(role=AgentRole.RESEARCH, available_tools=["search_api"])
    theirs = terminating_agent(
        role=AgentRole.ANOMALY_DETECTION, available_tools=["anomaly_scan"]
    )

    prompt = engine._build_system_prompt(mine)

    assert "search_api" in prompt
    assert "anomaly_scan" not in prompt
    assert AgentRole.ANOMALY_DETECTION.value not in prompt

    other_prompt = engine._build_system_prompt(theirs)
    assert "anomaly_scan" in other_prompt
    assert "search_api" not in other_prompt


def test_prompt_includes_tool_descriptions_when_a_registry_is_available() -> None:
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="search_api",
            description="Query the unified search API",
            category=ToolCategory.SEARCH,
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    engine = AgentLoopEngine(tool_registry=registry)
    prompt = engine._build_system_prompt(
        terminating_agent(available_tools=["search_api"])
    )

    assert "Query the unified search API" in prompt


def test_prompt_handles_an_agent_with_no_tools() -> None:
    prompt = AgentLoopEngine()._build_system_prompt(terminating_agent(available_tools=[]))
    assert "no tools" in prompt.lower()


@pytest.mark.asyncio
async def test_run_builds_a_prompt_when_none_is_supplied() -> None:
    """The documented signature accepts a prompt; the engine builds one otherwise."""
    agent = terminating_agent(steps=1)
    result = await AgentLoopEngine().run(agent, payload(), system_prompt=None)
    assert result.status is AgentExecutionStatus.COMPLETED


# --------------------------------------------------------------------------- #
# Property 18 - logging completeness
# --------------------------------------------------------------------------- #
def _assert_log_complete(log) -> None:
    assert log.input, "input must not be empty"
    assert isinstance(log.reasoning_trace, str) and log.reasoning_trace.strip()
    assert isinstance(log.selected_action, str) and log.selected_action.strip()
    assert log.output is not None


@given(
    reasoning=st.sampled_from(["", "   ", "considered the request"]),
    action=st.sampled_from(["", "respond", "search_api"]),
)
@hyp_settings(max_examples=30, deadline=None)
def test_property_18_log_entries_are_never_empty(reasoning: str, action: str) -> None:
    """Placeholders stand in when an agent supplies nothing."""
    output = AgentOutput(result={"a": 1}, reasoning=reasoning, action=action)
    log = AgentLoopEngine._build_iteration_log(0, payload(), output)

    _assert_log_complete(log)
    if not reasoning:
        assert log.reasoning_trace == NO_REASONING
    if not action:
        assert log.selected_action == ACTION_RESPOND


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_agent,expected_logs",
    [
        (lambda: terminating_agent(steps=3), 3),
        (lambda: looping_agent(), 2),          # cycle iteration is logged too
        (lambda: never_terminating_agent(), 10),
    ],
)
async def test_every_executed_iteration_is_logged(make_agent, expected_logs: int) -> None:
    """Requirement 5.5 logs each iteration, including the one that detects a cycle."""
    captured = []
    engine = AgentLoopEngine()
    original = engine._build_iteration_log

    def capture(iteration, task_payload, output):
        log = original(iteration, task_payload, output)
        captured.append(log)
        return log

    engine._build_iteration_log = capture
    await engine.run(make_agent(), payload())

    assert len(captured) == expected_logs
    for log in captured:
        _assert_log_complete(log)
    assert [log.iteration for log in captured] == list(range(expected_logs))


# --------------------------------------------------------------------------- #
# Tool invocation through the registry
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_selected_tool_is_invoked_through_the_registry() -> None:
    registry = ToolRegistry()
    calls: list[dict] = []

    async def handler(**kwargs):
        calls.append(kwargs)
        return {"results": ["a"], "total_count": 1}

    registry.register(
        ToolDefinition(
            name="search_api",
            description="Query the unified search API",
            category=ToolCategory.SEARCH,
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            output_schema={"type": "object"},
        ),
        handler=handler,
    )

    agent = tool_using_agent("search_api", tool_input={"query": "gpu pricing"})
    result = await AgentLoopEngine(tool_registry=registry).run(agent, payload())

    assert calls == [{"query": "gpu pricing"}]
    assert result.status is AgentExecutionStatus.COMPLETED


@pytest.mark.asyncio
async def test_a_tool_the_agent_may_not_use_is_not_invoked() -> None:
    registry = ToolRegistry()
    calls: list[dict] = []
    registry.register(
        ToolDefinition(
            name="search_api",
            description="Query the unified search API",
            category=ToolCategory.SEARCH,
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        ),
        handler=lambda **k: calls.append(k),
    )

    # The agent names the tool but does not list it among its own available tools.
    agent = ScriptedAgent(
        AgentRole.RESEARCH,
        [AgentOutput(result={}, reasoning="r", action="search_api",
                     should_terminate=True)],
        available_tools=[],
    )
    await AgentLoopEngine(tool_registry=registry).run(agent, payload())

    assert calls == []


@pytest.mark.asyncio
async def test_tool_errors_are_returned_to_the_agent_not_raised() -> None:
    """A failing tool becomes a structured result the agent can evaluate."""
    registry = ToolRegistry()

    def boom(**kwargs):
        raise RuntimeError("upstream down")

    registry.register(
        ToolDefinition(
            name="search_api",
            description="Query the unified search API",
            category=ToolCategory.SEARCH,
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            retryable=True,
        ),
        handler=boom,
    )

    agent = tool_using_agent("search_api", tool_input={})
    engine = AgentLoopEngine(tool_registry=registry)
    output, _steps = await engine._execute_iteration(agent, payload(), "prompt")

    assert output.result["tool_result"]["error_type"] == "execution_error"
    assert output.result["tool_result"]["retryable"] is True


# --------------------------------------------------------------------------- #
# Persistence into agent_loop_logs (Requirement 5.5)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_iteration_logs_are_persisted(pg_pool, workflow_id) -> None:
    agent = terminating_agent(steps=3)
    task = TaskPayload(
        workflow_id=workflow_id,
        step_id="research",
        task_type="procurement_justification",
        agent_role=AgentRole.RESEARCH,
    )

    await AgentLoopEngine(pg_pool=pg_pool).run(agent, task)

    async with pg_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT iteration, agent_role, reasoning_trace, selected_action,
                   input_data, output_data
              FROM agent_loop_logs
             WHERE workflow_id = $1::uuid
             ORDER BY iteration
            """,
            workflow_id,
        )
        await conn.execute(
            "DELETE FROM agent_loop_logs WHERE workflow_id = $1::uuid", workflow_id
        )

    assert [r["iteration"] for r in rows] == [0, 1, 2]
    for row in rows:
        assert row["agent_role"] == AgentRole.RESEARCH.value
        assert row["reasoning_trace"].strip()
        assert row["selected_action"].strip()
        assert row["input_data"] and row["output_data"]
