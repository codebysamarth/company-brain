"""Phase 11 verification: bottleneck detection (Requirement 10, Properties 32-35).

Metrics live in PostgreSQL, so these tests run against the live instance (skipped when
it is unreachable). Each detection test uses its own agent-role name, so histories from
different tests never mix.
"""
import asyncio
import uuid

import httpx
import numpy as np
import pytest
import pytest_asyncio
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st

from orchestrator.agents import AgentLoopEngine, ScriptedAgent, terminating_agent, tool_using_agent
from orchestrator.core import AgentRegistry, InMemoryEventEmitter, Orchestrator, StatePersister
from orchestrator.metrics import BottleneckDetector, MetricsStore
from orchestrator.models.agent import AgentOutput, AgentRole, TaskPayload
from orchestrator.models.events import MonitoringEventType
from orchestrator.models.tool import ToolCategory, ToolDefinition
from orchestrator.models.workflow import WorkflowDefinition, WorkflowStatus
from orchestrator.tools import SearchAPIClient, ToolRegistry, mock_search_transport, register_search_tool
from orchestrator.workflows import all_workflow_definitions
from orchestrator.workflows.agents import default_agents

HEALTH = [HealthCheck.function_scoped_fixture]
TASK = "procurement_justification"
DURATIONS = st.floats(min_value=0.0, max_value=100_000.0, allow_nan=False, allow_infinity=False)


def new_role() -> str:
    return f"role-{uuid.uuid4().hex[:10]}"


@pytest_asyncio.fixture
async def metrics(pg_pool, workflow_id):
    """A metrics store over live PostgreSQL; its rows are removed before the workflow's."""
    yield MetricsStore(pg_pool)
    async with pg_pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM execution_metrics WHERE workflow_id = $1::uuid", workflow_id
        )


async def seed(store: MetricsStore, workflow_id: str, role: str, durations) -> None:
    for duration in durations:
        await store.store(workflow_id, role, TASK, duration, 0, 0)


# --------------------------------------------------------------------------- #
# Property 32 - execution metric persistence completeness
# --------------------------------------------------------------------------- #
@given(
    duration=DURATIONS,
    tokens=st.integers(min_value=0, max_value=2**31 - 1),
    tools=st.integers(min_value=0, max_value=1_000),
)
@hyp_settings(max_examples=30, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_32_metrics_are_stored_and_retrievable(
    metrics, pg_pool, workflow_id, duration: float, tokens: int, tools: int
) -> None:
    role = new_role()
    await BottleneckDetector(metrics).record_execution(
        workflow_id, role, TASK, duration, tokens, tools
    )

    # A fresh store - as after a restart - reads back exactly what was recorded.
    rows = await MetricsStore(pg_pool).get_metrics(workflow_id, role)
    assert rows == [{
        "agent_role": role, "task_type": TASK, "duration_ms": duration,
        "token_usage": tokens, "tool_call_count": tools,
    }]


# --------------------------------------------------------------------------- #
# Property 33 - bottleneck detection at the p95 threshold
# --------------------------------------------------------------------------- #
@given(history=st.lists(DURATIONS, min_size=20, max_size=40), duration=DURATIONS)
@hyp_settings(max_examples=40, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_33_flagged_exactly_when_slower_than_historical_p95(
    metrics, workflow_id, history: list[float], duration: float
) -> None:
    role = new_role()
    await seed(metrics, workflow_id, role, history)

    flagged = await BottleneckDetector(metrics).record_execution(
        workflow_id, role, TASK, duration, 0, 0
    )

    assert flagged is bool(duration > np.percentile(history, 95))


@given(history=st.lists(DURATIONS, min_size=0, max_size=19))
@hyp_settings(max_examples=20, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_too_little_history_never_flags(metrics, workflow_id, history) -> None:
    role = new_role()
    await seed(metrics, workflow_id, role, history)
    emitter = InMemoryEventEmitter()

    flagged = await BottleneckDetector(metrics, emitter).record_execution(
        workflow_id, role, TASK, 1e9, 0, 0
    )

    assert flagged is False
    assert emitter.events == []


@pytest.mark.asyncio
async def test_threshold_is_per_role_and_task_type(metrics, workflow_id) -> None:
    role = new_role()
    await seed(metrics, workflow_id, role, [10.0] * 20)
    detector = BottleneckDetector(metrics)

    # The same slow run is judged against its own task type's history only.
    assert await detector.record_execution(workflow_id, role, "invoice_verification", 500, 0, 0) is False
    assert await detector.record_execution(workflow_id, new_role(), TASK, 500, 0, 0) is False
    assert await detector.record_execution(workflow_id, role, TASK, 500, 0, 0) is True


# --------------------------------------------------------------------------- #
# Property 34 - bottleneck event structure completeness
# --------------------------------------------------------------------------- #
@given(history=st.lists(st.floats(min_value=1, max_value=100), min_size=20, max_size=30))
@hyp_settings(max_examples=20, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_34_event_carries_exactly_the_four_fields(
    metrics, workflow_id, history: list[float]
) -> None:
    role = new_role()
    await seed(metrics, workflow_id, role, history)
    emitter = InMemoryEventEmitter()

    await BottleneckDetector(metrics, emitter).record_execution(
        workflow_id, role, TASK, 1_000.0, 0, 0
    )

    (event,) = emitter.events
    assert event.event_type is MonitoringEventType.BOTTLENECK_DETECTED
    assert event.workflow_id == workflow_id
    assert set(event.payload) == {"agent_role", "task_type", "observed_duration", "threshold"}
    assert all(value is not None for value in event.payload.values())
    assert event.payload["agent_role"] == role
    assert event.payload["task_type"] == TASK
    assert event.payload["observed_duration"] == 1_000.0
    assert event.payload["threshold"] == pytest.approx(np.percentile(history, 95))


# --------------------------------------------------------------------------- #
# Property 35 - adaptive response to persistent bottlenecks
# --------------------------------------------------------------------------- #
async def slow_runs(detector, workflow_id, role, count, start=1_000.0) -> None:
    """Each run slower than every earlier one, so each exceeds the historical p95."""
    for n in range(count):
        assert await detector.record_execution(
            workflow_id, role, TASK, start * (n + 2), 0, 0
        ) is True


@pytest.mark.asyncio
async def test_property_35_three_consecutive_bottlenecks_raise_the_limit_by_half(
    metrics, workflow_id
) -> None:
    role, other = new_role(), new_role()
    await seed(metrics, workflow_id, role, [10.0] * 20)
    detector = BottleneckDetector(metrics)

    await slow_runs(detector, workflow_id, role, 2)
    assert detector.timeout_for(role, 120) == 120  # two is not yet persistent

    await slow_runs(detector, workflow_id, role, 1, start=10_000.0)
    assert detector.timeout_for(role, 120) == pytest.approx(180)  # exactly +50%
    assert detector.timeout_for(other, 120) == 120  # other roles untouched

    await slow_runs(detector, workflow_id, role, 3, start=100_000.0)
    assert detector.timeout_for(role, 120) == pytest.approx(270)  # 120 x 1.5 x 1.5


@pytest.mark.asyncio
async def test_a_normal_run_breaks_the_streak(metrics, workflow_id) -> None:
    role = new_role()
    await seed(metrics, workflow_id, role, [10.0] * 20)
    detector = BottleneckDetector(metrics)

    await slow_runs(detector, workflow_id, role, 2)
    assert await detector.record_execution(workflow_id, role, TASK, 1.0, 0, 0) is False
    await slow_runs(detector, workflow_id, role, 2, start=10_000.0)

    assert detector.timeout_for(role, 120) == 120


class SlowAgent:
    role = AgentRole.RESEARCH
    max_iterations = 10
    available_tools: list[str] = []

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    async def execute(self, task_payload):
        await asyncio.sleep(self.seconds)
        return AgentOutput(result={}, reasoning="slow", action="respond", should_terminate=True)


def research_only_orchestrator(detector, agent, timeout) -> Orchestrator:
    from orchestrator.core import END, WorkflowGraph

    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, agent)
    orch = Orchestrator(
        agent_registry=registry, bottleneck_detector=detector, task_timeout_seconds=timeout
    )
    orch.register_workflow_definition(WorkflowDefinition(
        workflow_type=TASK, version="1.0.0",
        graph=WorkflowGraph(entry_point="research", nodes={"research": AgentRole.RESEARCH},
                            edges={"research": END}),
    ))
    return orch


def state(workflow_id: str) -> dict:
    return {
        "workflow_id": workflow_id, "workflow_type": TASK, "workflow_version": "1.0.0",
        "current_node": "research", "status": "running", "context": {},
        "agent_outputs": {}, "step_count": 0,
        "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00",
    }


@pytest.mark.asyncio
async def test_orchestrator_applies_the_raised_limit(metrics, workflow_id) -> None:
    """An agent that overruns the base limit finishes once its role's limit is raised."""
    detector = BottleneckDetector(metrics)
    orch = research_only_orchestrator(detector, SlowAgent(0.3), timeout=0.25)

    failed = await orch.execute_node(workflow_id, "research", state(workflow_id))
    assert failed["status"] == WorkflowStatus.FAILED.value

    detector.timeout_factors["research"] = 1.5  # 0.25 s -> 0.375 s
    finished = await orch.execute_node(workflow_id, "research", state(workflow_id))
    assert finished["status"] == WorkflowStatus.RUNNING.value
    assert finished["step_count"] == 1

    # Both invocations were recorded - the timed-out one included.
    rows = await metrics.get_metrics(workflow_id, "research")
    assert len(rows) == 2
    assert rows[0]["duration_ms"] >= 250


# --------------------------------------------------------------------------- #
# Requirement 10.1 / 10.4 - every invocation and transition is measured
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_a_workflow_run_records_every_invocation_and_transition(pg_pool) -> None:
    tools = ToolRegistry()
    register_search_tool(tools, SearchAPIClient(
        base_url="http://search.test",
        http_client=httpx.AsyncClient(transport=mock_search_transport()),
    ))
    agents = AgentRegistry()
    for role, agent in default_agents().items():
        agents.register(role, agent)
    agents.register(AgentRole.ANALYSIS, ScriptedAgent(
        AgentRole.ANALYSIS,
        [
            AgentOutput(result={"tool_input": {"query": "GPU pricing"}},
                        reasoning="check the market", action="search_api"),
            AgentOutput(result={"approved": True, "cost_analysis": {}},
                        reasoning="approved", action="respond", should_terminate=True),
        ],
        available_tools=["search_api"],
    ))
    store = MetricsStore(pg_pool)
    emitter = InMemoryEventEmitter()
    orch = Orchestrator(
        agent_registry=agents, tool_registry=tools, state_persister=StatePersister(pg_pool),
        event_emitter=emitter, bottleneck_detector=BottleneckDetector(store, emitter),
    )
    for definition in all_workflow_definitions():
        orch.register_workflow_definition(definition)

    wid = await orch.instantiate_workflow(TASK, {})
    try:
        final = await orch.run_workflow(wid)
        assert final["status"] == WorkflowStatus.COMPLETED.value

        research = await store.get_metrics(wid, "research")
        analysis = await store.get_metrics(wid, "analysis")
        docgen = await store.get_metrics(wid, "document_generation")
        assert len(research) == len(analysis) == len(docgen) == 1
        assert analysis[0]["tool_call_count"] == 1
        assert research[0]["tool_call_count"] == 1    # the research step's own search
        assert docgen[0]["tool_call_count"] == 0
        assert all(r[0]["token_usage"] > 0 and r[0]["duration_ms"] > 0
                   for r in (research, analysis, docgen))

        transitions = [
            e for e in emitter.events
            if e.event_type in (MonitoringEventType.STATE_TRANSITIONED,
                                MonitoringEventType.WORKFLOW_COMPLETED)
        ]
        assert len(transitions) == 3
        assert all(e.payload["duration_ms"] >= 0 for e in transitions)
    finally:
        async with pg_pool.acquire() as conn:
            await conn.execute("DELETE FROM execution_metrics WHERE workflow_id = $1::uuid", wid)
            await conn.execute("DELETE FROM workflow_instances WHERE workflow_id = $1::uuid", wid)


def payload() -> TaskPayload:
    return TaskPayload(workflow_id="wf-1", step_id="research", task_type=TASK,
                       agent_role=AgentRole.RESEARCH)


@pytest.mark.asyncio
async def test_loop_engine_counts_tool_calls_and_tokens() -> None:
    tools = ToolRegistry()
    tools.register(
        ToolDefinition(name="lookup", description="d", category=ToolCategory.DATABASE,
                       input_schema={"type": "object"}, output_schema={"type": "object"}),
        handler=lambda **k: {"ok": True},
    )
    engine = AgentLoopEngine(tool_registry=tools)

    with_tool = await engine.run(tool_using_agent("lookup"), payload())
    without = await engine.run(terminating_agent(steps=3), payload())
    again = await engine.run(terminating_agent(steps=3), payload())

    assert with_tool.tool_call_count == 1
    assert without.tool_call_count == 0
    assert without.token_usage > 0
    assert again.token_usage == without.token_usage  # deterministic
