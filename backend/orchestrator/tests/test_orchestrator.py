"""Phase 6 verification: the Orchestrator Core (Requirements 1 and 2).

Covers Properties 1, 2, 3, 4 and 7 from the implementation plan, plus Property 6, which
falls out of building state persistence here. Only the persistence tests need a database.
"""
import asyncio

import pytest
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st

from orchestrator.agents import ScriptedAgent, terminating_agent
from orchestrator.core import (
    END,
    AgentRegistry,
    InMemoryEventEmitter,
    Orchestrator,
    StatePersister,
    WorkflowGraph,
    WorkflowGraphError,
    WorkflowValidationError,
)
from orchestrator.models.agent import AgentOutput, AgentRole, TaskPayload
from orchestrator.models.events import MonitoringEventType
from orchestrator.models.workflow import WorkflowDefinition, WorkflowStatus

WORKFLOW_TYPE = "procurement_justification"
VERSION = "1.0.0"


def route_after_analysis(output: dict) -> str:
    return "approved" if output.get("approved") else "needs_more_research"


def procurement_graph(error_node: str | None = None) -> WorkflowGraph:
    """The document's procurement workflow shape: research, analysis, docgen."""
    nodes = {
        "research": AgentRole.RESEARCH,
        "analysis": AgentRole.ANALYSIS,
        "document_generation": AgentRole.DOCUMENT_GENERATION,
    }
    if error_node:
        nodes[error_node] = AgentRole.COMPLIANCE
    return WorkflowGraph(
        entry_point="research",
        nodes=nodes,
        edges={"research": "analysis", "document_generation": END},
        conditional_edges={
            "analysis": (
                route_after_analysis,
                {"approved": "document_generation", "needs_more_research": "research"},
            )
        },
        error_node=error_node,
    )


def make_state(workflow_id: str = "wf-1", node: str = "research") -> dict:
    return {
        "workflow_id": workflow_id,
        "workflow_type": WORKFLOW_TYPE,
        "workflow_version": VERSION,
        "current_node": node,
        "status": WorkflowStatus.RUNNING.value,
        "context": {},
        "agent_outputs": {},
        "step_count": 0,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def build_orchestrator(
    graph: WorkflowGraph | None = None,
    roles: list[AgentRole] | None = None,
    **kwargs,
) -> tuple[Orchestrator, AgentRegistry, InMemoryEventEmitter]:
    graph = graph or procurement_graph()
    registry = AgentRegistry()
    for role in roles if roles is not None else graph.required_roles():
        registry.register(role, terminating_agent(role=role, steps=1))
    emitter = InMemoryEventEmitter()
    orch = Orchestrator(
        agent_registry=registry, event_emitter=emitter, **kwargs
    )
    orch.register_workflow_definition(
        WorkflowDefinition(
            workflow_type=WORKFLOW_TYPE,
            version=VERSION,
            graph=graph,
            required_agent_roles=[r.value for r in graph.required_roles()],
        )
    )
    return orch, registry, emitter


# --------------------------------------------------------------------------- #
# Property 1 - task routing correctness
# --------------------------------------------------------------------------- #
class SpyAgent(ScriptedAgent):
    """Records the payload it was given, so routing can be inspected."""

    def __init__(self, role: AgentRole) -> None:
        super().__init__(
            role,
            [AgentOutput(result={"by": role.value}, reasoning="r", action="respond",
                         should_terminate=True)],
        )


@given(node_index=st.integers(min_value=0, max_value=2))
@hyp_settings(max_examples=20, deadline=None)
@pytest.mark.asyncio
async def test_property_1_task_routes_to_the_role_matching_the_node(
    node_index: int,
) -> None:
    """A node's task reaches the agent registered for that node's role, never another."""
    graph = procurement_graph()
    node_name = list(graph.nodes)[node_index]
    expected_role = graph.nodes[node_name]

    registry = AgentRegistry()
    spies = {role: SpyAgent(role) for role in graph.required_roles()}
    for role, agent in spies.items():
        registry.register(role, agent)

    orch = Orchestrator(agent_registry=registry)
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version=VERSION, graph=graph,
                           required_agent_roles=[r.value for r in graph.required_roles()])
    )

    state = await orch.execute_node("wf-1", node_name, make_state())

    assert spies[expected_role].call_count == 1
    for role, agent in spies.items():
        if role is not expected_role:
            assert agent.call_count == 0
    assert state["agent_outputs"][node_name] == {"by": expected_role.value}


@pytest.mark.asyncio
async def test_execute_node_rejects_a_node_with_no_registered_agent() -> None:
    graph = procurement_graph()
    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, terminating_agent(steps=1))
    orch = Orchestrator(agent_registry=registry)
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version=VERSION, graph=graph)
    )

    with pytest.raises(WorkflowValidationError, match="No agent registered"):
        await orch.execute_node("wf-1", "analysis", make_state())


def test_agent_registry_reports_missing_roles() -> None:
    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, object())

    assert registry.validate_roles([AgentRole.RESEARCH]) == []
    assert registry.validate_roles([AgentRole.ANALYSIS]) == [AgentRole.ANALYSIS]
    assert AgentRole.RESEARCH in registry
    assert len(registry) == 1


# --------------------------------------------------------------------------- #
# Property 2 - state transition correctness
# --------------------------------------------------------------------------- #
@given(approved=st.booleans())
@hyp_settings(max_examples=20, deadline=None)
def test_property_2_conditional_edges_yield_exactly_one_next_node(
    approved: bool,
) -> None:
    """The branch taken matches the condition the agent output satisfies."""
    graph = procurement_graph()
    result = graph.next_node("analysis", {"approved": approved})

    assert result == ("document_generation" if approved else "research")
    # Exactly one successor, and it is one of the declared branches.
    assert result in graph.successors("analysis")


def test_unconditional_edge_has_a_single_successor() -> None:
    graph = procurement_graph()
    assert graph.next_node("research", {}) == "analysis"
    assert graph.successors("research") == ["analysis"]


def test_terminal_node_routes_to_end() -> None:
    assert procurement_graph().next_node("document_generation", {}) == END


def test_router_returning_an_unmapped_branch_is_rejected() -> None:
    """An unknown branch is an error, never a silent guess."""
    graph = WorkflowGraph(
        entry_point="a",
        nodes={"a": AgentRole.RESEARCH, "b": AgentRole.ANALYSIS},
        conditional_edges={"a": (lambda out: "nonexistent", {"ok": "b"})},
        edges={"b": END},
    )
    with pytest.raises(WorkflowGraphError, match="not one of"):
        graph.next_node("a", {})


def test_graph_rejects_a_node_with_both_edge_kinds() -> None:
    graph = WorkflowGraph(
        entry_point="a",
        nodes={"a": AgentRole.RESEARCH, "b": AgentRole.ANALYSIS},
        edges={"a": "b", "b": END},
        conditional_edges={"a": (lambda o: "ok", {"ok": "b"})},
    )
    with pytest.raises(WorkflowGraphError, match="ambiguous"):
        graph.validate()


@pytest.mark.parametrize(
    "graph,message",
    [
        (WorkflowGraph(entry_point="a", nodes={}), "at least one node"),
        (
            WorkflowGraph(entry_point="missing", nodes={"a": AgentRole.RESEARCH}),
            "Entry point",
        ),
        (
            WorkflowGraph(entry_point="a", nodes={"a": AgentRole.RESEARCH},
                          edges={"a": "nowhere"}),
            "not a node",
        ),
    ],
)
def test_malformed_graphs_are_rejected(graph: WorkflowGraph, message: str) -> None:
    with pytest.raises(WorkflowGraphError, match=message):
        graph.validate()


@pytest.mark.asyncio
async def test_transition_persists_before_emitting() -> None:
    """A crash must never announce a transition that was not stored."""
    order: list[str] = []

    class RecordingPersister(StatePersister):
        async def save(self, state):
            order.append("persist")

    class RecordingEmitter(InMemoryEventEmitter):
        async def emit(self, event):
            order.append("emit")
            await super().emit(event)

    orch, _registry, _em = build_orchestrator()
    orch.state_persister = RecordingPersister()
    orch.event_emitter = RecordingEmitter()

    await orch.transition_state("wf-1", make_state(node="research"), {})

    assert order == ["persist", "emit"]


@pytest.mark.asyncio
async def test_reaching_the_end_completes_the_workflow() -> None:
    orch, _r, emitter = build_orchestrator()
    state = make_state(node="document_generation")

    result = await orch.transition_state("wf-1", state, {})

    assert result["status"] == WorkflowStatus.COMPLETED.value
    assert emitter.events[-1].event_type is MonitoringEventType.WORKFLOW_COMPLETED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status", [WorkflowStatus.CANCELLED, WorkflowStatus.COMPLETED, WorkflowStatus.FAILED]
)
async def test_finished_workflows_make_no_further_transitions(status) -> None:
    orch, _r, _e = build_orchestrator()
    state = make_state()
    state["status"] = status.value

    result = await orch.transition_state("wf-1", state, {})

    assert result == state


# --------------------------------------------------------------------------- #
# Property 3 - context inclusion in the task payload
# --------------------------------------------------------------------------- #
class FakeContextStore:
    def __init__(self, context: dict) -> None:
        self._context = context
        self.stored: list[tuple[str, str, dict]] = []
        self.completed: list[str] = []

    async def get_context(self, workflow_id: str) -> dict:
        return dict(self._context)

    async def store_agent_output(self, workflow_id, step_id, output) -> None:
        self.stored.append((workflow_id, step_id, output))

    async def mark_workflow_complete(self, workflow_id) -> None:
        self.completed.append(workflow_id)


@given(
    context=st.dictionaries(
        st.text(min_size=1, max_size=10),
        st.dictionaries(st.text(min_size=1, max_size=5), st.integers(), max_size=3),
        max_size=6,
    )
)
@hyp_settings(max_examples=30, deadline=None)
@pytest.mark.asyncio
async def test_property_3_payload_carries_every_context_entry(context: dict) -> None:
    """The task payload contains all context stored for that workflow at routing time."""
    captured: list[TaskPayload] = []

    class CapturingAgent(SpyAgent):
        async def execute(self, task_payload: TaskPayload):
            captured.append(task_payload)
            return await super().execute(task_payload)

    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, CapturingAgent(AgentRole.RESEARCH))
    for role in (AgentRole.ANALYSIS, AgentRole.DOCUMENT_GENERATION):
        registry.register(role, SpyAgent(role))

    orch = Orchestrator(
        agent_registry=registry, context_store=FakeContextStore(context)
    )
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version=VERSION,
                           graph=procurement_graph())
    )

    await orch.execute_node("wf-1", "research", make_state())

    assert captured[0].context == context


@pytest.mark.asyncio
async def test_agent_output_is_written_to_the_context_store() -> None:
    store = FakeContextStore({})
    orch, _r, _e = build_orchestrator(context_store=store)

    await orch.execute_node("wf-1", "research", make_state())

    assert store.stored and store.stored[0][1] == "research"


# --------------------------------------------------------------------------- #
# Property 4 - task timeout enforcement
# --------------------------------------------------------------------------- #
class SlowAgent:
    """An agent that never finishes in time."""

    role = AgentRole.RESEARCH
    max_iterations = 10
    available_tools: list[str] = []

    def __init__(self) -> None:
        self.cancelled = False

    async def execute(self, task_payload):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return AgentOutput(result={}, reasoning="r", action="respond")


@pytest.mark.asyncio
async def test_property_4_overrunning_agent_fails_the_workflow() -> None:
    """With no error node declared, the workflow ends failed."""
    graph = procurement_graph()
    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, SlowAgent())
    for role in (AgentRole.ANALYSIS, AgentRole.DOCUMENT_GENERATION):
        registry.register(role, terminating_agent(role=role, steps=1))

    emitter = InMemoryEventEmitter()
    orch = Orchestrator(
        agent_registry=registry, event_emitter=emitter, task_timeout_seconds=0.05
    )
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version=VERSION, graph=graph)
    )

    state = await orch.execute_node("wf-1", "research", make_state())

    assert state["status"] == WorkflowStatus.FAILED.value
    assert state["agent_outputs"]["research"]["status"] == "timeout"
    assert emitter.events[-1].event_type is MonitoringEventType.WORKFLOW_FAILED


@pytest.mark.asyncio
async def test_property_4_overrunning_agent_follows_a_declared_error_path() -> None:
    """With an error node declared, the workflow routes there instead."""
    graph = procurement_graph(error_node="remediation")
    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, SlowAgent())
    for role in (AgentRole.ANALYSIS, AgentRole.DOCUMENT_GENERATION, AgentRole.COMPLIANCE):
        registry.register(role, terminating_agent(role=role, steps=1))

    orch = Orchestrator(agent_registry=registry, task_timeout_seconds=0.05)
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version=VERSION, graph=graph)
    )

    state = await orch.execute_node("wf-1", "research", make_state())

    assert state["current_node"] == "remediation"
    assert state["status"] == WorkflowStatus.RUNNING.value
    assert state["agent_outputs"]["research"]["status"] == "timeout"


@pytest.mark.asyncio
async def test_overrunning_agent_is_cancelled_not_left_running() -> None:
    agent = SlowAgent()
    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, agent)
    orch = Orchestrator(agent_registry=registry, task_timeout_seconds=0.05)
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version=VERSION,
                           graph=procurement_graph())
    )

    await orch.execute_node("wf-1", "research", make_state())
    await asyncio.sleep(0.01)

    assert agent.cancelled is True


def test_default_timeout_is_the_documented_limit() -> None:
    orch = Orchestrator(agent_registry=AgentRegistry())
    assert orch.task_timeout_seconds == 120


@pytest.mark.asyncio
async def test_background_run_follows_the_error_path_to_completion(pg_pool) -> None:
    """A timed-out step is routed to the declared error node, which then runs."""
    registry = AgentRegistry()
    registry.register(AgentRole.RESEARCH, SlowAgent())
    for role in (AgentRole.ANALYSIS, AgentRole.DOCUMENT_GENERATION, AgentRole.COMPLIANCE):
        registry.register(role, terminating_agent(role=role, steps=1))
    persister = StatePersister(pg_pool)
    orch = Orchestrator(
        agent_registry=registry, state_persister=persister, task_timeout_seconds=0.05
    )
    orch.register_workflow_definition(WorkflowDefinition(
        workflow_type=WORKFLOW_TYPE, version=VERSION,
        graph=procurement_graph(error_node="remediation"),
    ))

    workflow_id = await orch.instantiate_workflow(WORKFLOW_TYPE, {})
    try:
        final = await orch.run_workflow(workflow_id)

        assert final["agent_outputs"]["research"]["status"] == "timeout"
        assert "remediation" in final["agent_outputs"]  # the error node ran
        assert final["status"] == WorkflowStatus.COMPLETED.value
        assert await persister.load(workflow_id) == final
    finally:
        async with pg_pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM workflow_instances WHERE workflow_id = $1::uuid", workflow_id
            )


# --------------------------------------------------------------------------- #
# Property 7 - agent role validation on instantiation
# --------------------------------------------------------------------------- #
@given(missing_count=st.integers(min_value=1, max_value=3))
@hyp_settings(max_examples=15, deadline=None)
@pytest.mark.asyncio
async def test_property_7_unregistered_roles_reject_instantiation(
    missing_count: int,
) -> None:
    """Instantiation fails when any required role is unregistered."""
    graph = procurement_graph()
    all_roles = graph.required_roles()
    registered = all_roles[: len(all_roles) - missing_count]

    orch, _registry, _em = build_orchestrator(graph=graph, roles=registered)

    with pytest.raises(WorkflowValidationError, match="not.*registered"):
        await orch.instantiate_workflow(WORKFLOW_TYPE, {})


@pytest.mark.asyncio
async def test_instantiation_succeeds_when_every_role_is_registered() -> None:
    orch, _r, _e = build_orchestrator()
    workflow_id = await orch.instantiate_workflow(WORKFLOW_TYPE, {"amount": 1})
    assert workflow_id


@pytest.mark.asyncio
async def test_unknown_workflow_type_is_rejected() -> None:
    orch, _r, _e = build_orchestrator()
    with pytest.raises(WorkflowValidationError, match="No definition"):
        await orch.instantiate_workflow("not_a_workflow", {})


# --------------------------------------------------------------------------- #
# Version isolation groundwork (Requirement 2.5)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_instance_records_the_version_it_started_on() -> None:
    orch, registry, _e = build_orchestrator()

    # Deploy a newer version after the definition is already registered.
    orch.register_workflow_definition(
        WorkflowDefinition(workflow_type=WORKFLOW_TYPE, version="2.0.0",
                           graph=procurement_graph())
    )

    assert orch.get_definition(WORKFLOW_TYPE, VERSION).version == VERSION
    assert orch.get_definition(WORKFLOW_TYPE).version == "2.0.0"
    # Both versions remain retrievable, so an in-progress instance keeps its own.
    assert len(orch.workflow_definitions) == 2


# --------------------------------------------------------------------------- #
# Property 6 - state persistence round-trip (needs a database)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_property_6_persisted_state_round_trips(pg_pool, workflow_id) -> None:
    persister = StatePersister(pg_pool)
    state = make_state(workflow_id=workflow_id, node="analysis")
    state["agent_outputs"] = {"research": {"found": 3}}
    state["step_count"] = 2

    await persister.save(state)
    loaded = await persister.load(workflow_id)

    assert loaded == state


@pytest.mark.asyncio
async def test_instantiation_persists_the_initial_state(pg_pool) -> None:
    persister = StatePersister(pg_pool)
    orch, _r, _e = build_orchestrator(state_persister=persister)

    workflow_id = await orch.instantiate_workflow(WORKFLOW_TYPE, {"amount": 42})
    try:
        loaded = await persister.load(workflow_id)
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT workflow_type, workflow_version, status, current_node
                  FROM workflow_instances WHERE workflow_id = $1::uuid
                """,
                workflow_id,
            )

        assert loaded["workflow_type"] == WORKFLOW_TYPE
        assert loaded["current_node"] == "research"
        assert row["workflow_version"] == VERSION
        assert row["status"] == WorkflowStatus.RUNNING.value
    finally:
        async with pg_pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM workflow_instances WHERE workflow_id = $1::uuid",
                workflow_id,
            )


@pytest.mark.asyncio
async def test_property_7_failed_instantiation_leaves_no_row(pg_pool) -> None:
    """A rejected instantiation must not create a workflow instance."""
    persister = StatePersister(pg_pool)
    graph = procurement_graph()
    orch, _r, _e = build_orchestrator(
        graph=graph, roles=[AgentRole.RESEARCH], state_persister=persister
    )

    async with pg_pool.acquire() as conn:
        before = await conn.fetchval("SELECT count(*) FROM workflow_instances")

    with pytest.raises(WorkflowValidationError):
        await orch.instantiate_workflow(WORKFLOW_TYPE, {})

    async with pg_pool.acquire() as conn:
        after = await conn.fetchval("SELECT count(*) FROM workflow_instances")

    assert before == after
