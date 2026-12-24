"""Phase 7 verification: the business workflow definitions (Requirement 9).

Covers Property 5 (structure validity), Property 8 (version isolation) and Property 31
(output document conformance), plus the documented shape of each of the four workflows.
No datastore required.
"""
import pytest
from hypothesis import given, settings as hyp_settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from langgraph.graph import END as LANGGRAPH_END

from orchestrator.agents import AgentLoopEngine
from orchestrator.core import (
    END,
    AgentRegistry,
    InMemoryEventEmitter,
    Orchestrator,
    WorkflowGraph,
)
from orchestrator.models.agent import AgentRole
from orchestrator.models.events import MonitoringEventType
from orchestrator.models.workflow import WorkflowStatus
from orchestrator.workflows import (
    WORKFLOW_MODULES,
    all_workflow_definitions,
    build_output_document,
    invoice_verification,
    output_schema_for,
    procurement,
    prompt_regression,
    vendor_onboarding,
)
from orchestrator.workflows.agents import default_agents
from orchestrator.workflows.builder import build_state_graph, make_definition

ALL_TYPES = list(WORKFLOW_MODULES)


# --------------------------------------------------------------------------- #
# Requirement 9.1-9.4 - the four documented workflows exist with the right shape
# --------------------------------------------------------------------------- #
def test_all_four_business_workflows_are_defined() -> None:
    assert set(ALL_TYPES) == {
        "procurement_justification",
        "vendor_onboarding",
        "invoice_verification",
        "prompt_regression_test",
    }


def test_procurement_matches_its_documented_shape() -> None:
    """research -> analysis -> (approved | needs_more_research) -> docgen -> END."""
    graph = procurement.build_graph()

    assert graph.entry_point == "research"
    assert graph.nodes == {
        "research": AgentRole.RESEARCH,
        "analysis": AgentRole.ANALYSIS,
        "document_generation": AgentRole.DOCUMENT_GENERATION,
    }
    assert graph.next_node("research", {}) == "analysis"
    assert graph.next_node("analysis", {"approved": True}) == "document_generation"
    assert graph.next_node("analysis", {"approved": False}) == "research"
    assert graph.next_node("document_generation", {}) == END


def test_vendor_onboarding_matches_its_documented_shape() -> None:
    """compliance -> verification -> (compliant | non_compliant) -> approval -> END."""
    graph = vendor_onboarding.build_graph()

    assert graph.entry_point == "compliance_check"
    assert graph.nodes == {
        "compliance_check": AgentRole.COMPLIANCE,
        "document_verification": AgentRole.DOCUMENT_VERIFICATION,
        "approval_routing": AgentRole.APPROVAL_ROUTING,
    }
    assert graph.next_node("compliance_check", {}) == "document_verification"
    assert graph.next_node("document_verification", {"compliant": True}) == "approval_routing"
    assert graph.next_node("document_verification", {"compliant": False}) == "compliance_check"
    assert graph.next_node("approval_routing", {}) == END


@pytest.mark.parametrize(
    "module,entry,chain",
    [
        (
            invoice_verification,
            "data_extraction",
            ["data_extraction", "cross_referencing", "anomaly_detection"],
        ),
        (
            prompt_regression,
            "test_generation",
            ["test_generation", "test_execution", "comparison"],
        ),
    ],
)
def test_linear_workflows_match_their_documented_chain(module, entry, chain) -> None:
    graph = module.build_graph()

    assert graph.entry_point == entry
    assert list(graph.nodes) == chain
    for source, target in zip(chain, chain[1:]):
        assert graph.next_node(source, {}) == target
    assert graph.next_node(chain[-1], {}) == END
    # Linear workflows have no branches at all.
    assert graph.conditional_edges == {}


def test_every_step_has_its_own_distinct_agent_role() -> None:
    """A workflow's steps must be distinguishable when routed and when logged."""
    for workflow_type, module in WORKFLOW_MODULES.items():
        roles = list(module.build_graph().nodes.values())
        assert len(roles) == len(set(roles)), workflow_type


# --------------------------------------------------------------------------- #
# Property 5 - workflow definition structure validity
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("workflow_type", ALL_TYPES)
def test_property_5_every_definition_is_structurally_valid(workflow_type: str) -> None:
    """Every node maps to an agent role and every edge targets a node or the end."""
    graph = WORKFLOW_MODULES[workflow_type].build_graph()
    graph.validate()  # raises if malformed

    for node, role in graph.nodes.items():
        assert isinstance(role, AgentRole), node

    targets = list(graph.edges.values())
    for _router, branches in graph.conditional_edges.values():
        targets.extend(branches.values())
    for target in targets:
        assert target == END or target in graph.nodes


@pytest.mark.parametrize("workflow_type", ALL_TYPES)
def test_property_5_definition_compiles_to_a_state_graph(workflow_type: str) -> None:
    """The description compiles into a LangGraph StateGraph (Requirement 2.1)."""
    module = WORKFLOW_MODULES[workflow_type]
    graph = module.build_graph()
    compiled = module.build_compiled_graph()

    rendered = compiled.get_graph()
    node_names = set(rendered.nodes)
    for node in graph.nodes:
        assert node in node_names

    edges = {(e.source, e.target) for e in rendered.edges}
    for source, target in graph.edges.items():
        assert (source, LANGGRAPH_END if target == END else target) in edges
    for source, (_router, branches) in graph.conditional_edges.items():
        for target in branches.values():
            assert (source, LANGGRAPH_END if target == END else target) in edges


@pytest.mark.parametrize("workflow_type", ALL_TYPES)
def test_definitions_declare_the_roles_their_nodes_need(workflow_type: str) -> None:
    definition = WORKFLOW_MODULES[workflow_type].build_workflow()
    graph = WORKFLOW_MODULES[workflow_type].build_graph()

    assert set(definition.required_agent_roles) == {r.value for r in graph.required_roles()}
    assert definition.version == "1.0.0"
    assert definition.output_schema


def test_every_definition_serialises_for_storage() -> None:
    """The description is plain data, so it fits the stored definition column."""
    import orjson

    for workflow_type, module in WORKFLOW_MODULES.items():
        as_dict = module.build_graph().to_dict()
        restored = orjson.loads(orjson.dumps(as_dict))
        assert restored["entry_point"] == as_dict["entry_point"]
        assert set(restored["nodes"]) == set(as_dict["nodes"]), workflow_type


# --------------------------------------------------------------------------- #
# Property 31 - output document conformance
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("workflow_type", ALL_TYPES)
def test_output_schemas_are_valid_json_schema(workflow_type: str) -> None:
    Draft202012Validator.check_schema(output_schema_for(workflow_type))


async def run_workflow(
    workflow_type: str,
    approved: bool = True,
    compliant: bool = True,
    max_steps: int | None = None,
    emitter: InMemoryEventEmitter | None = None,
    max_loops: int | None = None,
) -> tuple[dict, dict]:
    """Drive a workflow to completion and return its final state and document."""
    registry = AgentRegistry()
    for role, agent in default_agents(approved=approved, compliant=compliant).items():
        registry.register(role, agent)

    builders = {
        wtype: module.build_output_document
        for wtype, module in WORKFLOW_MODULES.items()
    }
    emitter = emitter if emitter is not None else InMemoryEventEmitter()
    orch = Orchestrator(
        agent_registry=registry,
        event_emitter=emitter,
        loop_engine=AgentLoopEngine(),
        document_builders=builders,
        max_workflow_steps=max_steps,
        max_workflow_loops=max_loops,
    )
    for definition in all_workflow_definitions():
        orch.register_workflow_definition(definition)

    workflow_id = await orch.instantiate_workflow(workflow_type, {})
    graph = WORKFLOW_MODULES[workflow_type].build_graph()
    state = {
        "workflow_id": workflow_id,
        "workflow_type": workflow_type,
        "workflow_version": "1.0.0",
        "current_node": graph.entry_point,
        "status": WorkflowStatus.RUNNING.value,
        "context": {},
        "agent_outputs": {},
        "step_count": 0,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }

    # Walk the workflow until it terminates, bounded so a loop cannot hang the test.
    for _ in range(12):
        node = state["current_node"]
        state = await orch.execute_node(workflow_id, node, state)
        state = await orch.transition_state(
            workflow_id, state, state["agent_outputs"].get(node, {})
        )
        if state["status"] in (WorkflowStatus.COMPLETED.value, WorkflowStatus.FAILED.value):
            break

    completed = emitter.events_of_type(MonitoringEventType.WORKFLOW_COMPLETED)
    document = completed[-1].payload["output_document"] if completed else {}
    return state, document


@pytest.mark.asyncio
@pytest.mark.parametrize("workflow_type", ALL_TYPES)
async def test_property_31_completed_workflow_document_conforms_to_its_schema(
    workflow_type: str,
) -> None:
    """A completed run produces a document valid against that workflow's schema."""
    state, document = await run_workflow(workflow_type)

    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert document, "a completed workflow must produce an output document"
    Draft202012Validator(output_schema_for(workflow_type)).validate(document)
    assert document["workflow_type"] == workflow_type


# --------------------------------------------------------------------------- #
# Loop limit - each conditional loop-back may be taken at most twice
# --------------------------------------------------------------------------- #
LOOPING = [
    ("procurement_justification", {"approved": False}, "analysis->research", "research"),
    ("vendor_onboarding", {"compliant": False}, "document_verification->compliance_check",
     "compliance_check"),
]


def test_default_workflow_loop_limit() -> None:
    assert Orchestrator(agent_registry=AgentRegistry()).max_workflow_loops == 2


@pytest.mark.parametrize("workflow_type", ALL_TYPES)
def test_loop_back_edges_are_exactly_the_documented_returns(workflow_type: str) -> None:
    expected = {
        "procurement_justification": {("analysis", "research")},
        "vendor_onboarding": {("document_verification", "compliance_check")},
        "invoice_verification": set(),
        "prompt_regression_test": set(),
    }[workflow_type]
    assert WORKFLOW_MODULES[workflow_type].build_graph().loop_back_edges() == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("workflow_type,flags,edge,loop_target", LOOPING)
async def test_loop_back_is_taken_twice_then_the_workflow_fails(
    workflow_type: str, flags: dict, edge: str, loop_target: str
) -> None:
    """Two loop-backs are allowed; a third ends the run failed rather than cycling."""
    emitter = InMemoryEventEmitter()
    state, document = await run_workflow(workflow_type, emitter=emitter, **flags)

    assert state["status"] == WorkflowStatus.FAILED.value
    # Three passes over the two looping steps: the first, plus two loop-backs.
    assert state["step_count"] == 6
    assert state["context"]["loop_counts"] == {edge: 2}
    assert document == {}

    failed = emitter.events_of_type(MonitoringEventType.WORKFLOW_FAILED)
    assert len(failed) == 1
    assert failed[0].payload["to_node"] == loop_target
    assert failed[0].payload["loop_count"] == 2
    assert "Loop limit" in failed[0].payload["reason"]


@pytest.mark.asyncio
@pytest.mark.parametrize("workflow_type,flags,edge,loop_target", LOOPING)
async def test_failed_run_keeps_its_state_for_resume_or_restart(
    workflow_type: str, flags: dict, edge: str, loop_target: str
) -> None:
    """Stopping at the limit leaves every agent output in place."""
    state, _document = await run_workflow(workflow_type, **flags)

    assert loop_target in state["agent_outputs"]
    assert state["current_node"] != loop_target  # stopped before looping again


@pytest.mark.asyncio
@pytest.mark.parametrize("loops", [0, 1, 3])
async def test_loop_limit_is_configurable(loops: int) -> None:
    state, _document = await run_workflow(
        "procurement_justification", approved=False, max_loops=loops
    )

    assert state["status"] == WorkflowStatus.FAILED.value
    assert state["step_count"] == 2 * (loops + 1)


@pytest.mark.asyncio
async def test_loop_counts_are_only_kept_for_loop_backs() -> None:
    """Forward transitions never count towards the limit."""
    state, _document = await run_workflow("procurement_justification")

    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert "loop_counts" not in state["context"]


# --------------------------------------------------------------------------- #
# Workflow step ceiling - backstop behind the loop limit
# --------------------------------------------------------------------------- #
def test_default_workflow_step_limit() -> None:
    assert Orchestrator(agent_registry=AgentRegistry()).max_workflow_steps == 25


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "workflow_type,flags",
    [
        ("procurement_justification", {"approved": False}),
        ("vendor_onboarding", {"compliant": False}),
    ],
)
async def test_looping_workflow_fails_at_the_step_ceiling(
    workflow_type: str, flags: dict
) -> None:
    """A loop-back whose condition never holds ends failed instead of running forever."""
    emitter = InMemoryEventEmitter()
    # Loop limit raised so the step ceiling is what stops the run.
    state, document = await run_workflow(
        workflow_type, max_steps=4, emitter=emitter, max_loops=10, **flags
    )

    assert state["status"] == WorkflowStatus.FAILED.value
    assert state["step_count"] == 4
    assert document == {}
    failed = emitter.events_of_type(MonitoringEventType.WORKFLOW_FAILED)
    assert len(failed) == 1
    assert failed[0].payload["step_count"] == 4


@pytest.mark.asyncio
async def test_workflow_reaching_the_end_at_the_ceiling_still_completes() -> None:
    """The ceiling only stops a workflow that still has somewhere to go."""
    state, document = await run_workflow("invoice_verification", max_steps=3)

    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert state["step_count"] == 3
    assert document["workflow_type"] == "invoice_verification"


@given(agent_outputs=st.dictionaries(st.text(max_size=8), st.just({}), max_size=4))
@hyp_settings(max_examples=30, deadline=None)
def test_property_31_documents_carry_their_schema_fields_for_any_inputs(
    agent_outputs: dict,
) -> None:
    """Even with missing agent outputs, the document keeps its required shape."""
    for workflow_type in ALL_TYPES:
        document = build_output_document(workflow_type, agent_outputs)
        Draft202012Validator(output_schema_for(workflow_type)).validate(document)


def test_unknown_workflow_type_has_no_document_builder() -> None:
    with pytest.raises(KeyError):
        build_output_document("not_a_workflow", {})


# --------------------------------------------------------------------------- #
# Property 8 - workflow version isolation
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_property_8_in_progress_instance_keeps_its_original_version() -> None:
    """Deploying a new version must not change a running instance's behaviour."""
    registry = AgentRegistry()
    for role, agent in default_agents().items():
        registry.register(role, agent)

    orch = Orchestrator(agent_registry=registry, loop_engine=AgentLoopEngine())
    orch.register_workflow_definition(procurement.build_workflow())

    workflow_id = await orch.instantiate_workflow("procurement_justification", {})
    state = {
        "workflow_id": workflow_id,
        "workflow_type": "procurement_justification",
        "workflow_version": "1.0.0",
        "current_node": "research",
        "status": WorkflowStatus.RUNNING.value,
        "context": {},
        "agent_outputs": {},
        "step_count": 0,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }

    # Deploy a different v2 shape while the instance is mid-run.
    v2_graph = WorkflowGraph(
        entry_point="research",
        nodes={"research": AgentRole.RESEARCH},
        edges={"research": END},
    )
    orch.register_workflow_definition(
        make_definition(
            "procurement_justification", "2.0.0", v2_graph, procurement.OUTPUT_SCHEMA
        )
    )

    # The in-progress instance still follows v1: research leads to analysis.
    state = await orch.execute_node(workflow_id, "research", state)
    state = await orch.transition_state(workflow_id, state, {})

    assert state["workflow_version"] == "1.0.0"
    assert state["current_node"] == "analysis"
    assert state["status"] == WorkflowStatus.RUNNING.value

    # ...and runs every remaining v1 step - analysis does not even exist in v2 - to
    # completion on v1's graph.
    for node in ("analysis", "document_generation"):
        state = await orch.execute_node(workflow_id, node, state)
        state = await orch.transition_state(
            workflow_id, state, state["agent_outputs"][node]
        )
    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert state["step_count"] == 3
    assert set(state["agent_outputs"]) == {"research", "analysis", "document_generation"}

    # Both versions remain registered and distinct.
    assert orch.get_definition("procurement_justification", "1.0.0").version == "1.0.0"
    assert orch.get_definition("procurement_justification", "2.0.0").version == "2.0.0"
    v1_graph = orch.get_definition("procurement_justification", "1.0.0").graph
    assert set(v1_graph.nodes) == {"research", "analysis", "document_generation"}


@pytest.mark.asyncio
async def test_a_new_instance_starts_on_the_newest_version() -> None:
    registry = AgentRegistry()
    for role, agent in default_agents().items():
        registry.register(role, agent)

    orch = Orchestrator(agent_registry=registry, loop_engine=AgentLoopEngine())
    orch.register_workflow_definition(procurement.build_workflow())

    orch.register_workflow_definition(
        make_definition(
            "procurement_justification", "2.0.0",
            WorkflowGraph(entry_point="research",
                          nodes={"research": AgentRole.RESEARCH},
                          edges={"research": END}),
            procurement.OUTPUT_SCHEMA,
        )
    )

    assert orch.get_definition("procurement_justification").version == "2.0.0"
