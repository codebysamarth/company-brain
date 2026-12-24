"""Search in the business workflows: Team 1a's results reach Team 1c's documents.

The first information-gathering step of each workflow queries the Search API with a
query built from the workflow's input parameters (Requirement 6.1-6.2); the results are
returned in that step's output and summarised in the output document (Requirement 9.5).

In-process runs use an in-memory persister (so input parameters are stored and read back
as in the service) and the Search API stand-in in Team 1a's shape, recording every
request. The last test drives the assembled service under uvicorn.
"""
import json

import httpx
import pytest
from hypothesis import given, settings as hyp_settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from orchestrator.agents import AgentLoopEngine
from orchestrator.core import AgentRegistry, InMemoryEventEmitter, Orchestrator
from orchestrator.models.agent import AgentRole, TaskPayload
from orchestrator.models.events import MonitoringEventType
from orchestrator.models.workflow import WorkflowStatus
from orchestrator.tools import SearchAPIClient, ToolRegistry, mock_search_transport, register_search_tool
from orchestrator.tools.search_mock import mock_results
from orchestrator.workflows import WORKFLOW_MODULES, all_workflow_definitions, output_schema_for
from orchestrator.workflows.agents import (
    MAX_QUERY_LENGTH,
    SearchingStubAgent,
    build_search_query,
    default_agents,
)
from orchestrator.workflows.builder import SEARCH_SCHEMA_PROPERTIES, search_evidence
from test_integration import create, env, serve, wait_until_done  # noqa: F401 - shared fixtures
from test_search_client import InMemoryContextStore

# Each workflow: the step that searches, its role, example inputs and the query they give.
CASES = {
    "procurement_justification": (
        "research", AgentRole.RESEARCH,
        {"item": "GPU cluster", "amount_usd": 48000},
        "GPU cluster vendor pricing and quotes"),
    "vendor_onboarding": (
        "compliance_check", AgentRole.COMPLIANCE,
        {"vendor_name": "Acme Supplies Ltd", "country": "IN"},
        "vendor onboarding compliance requirements Acme Supplies Ltd"),
    "invoice_verification": (
        "cross_referencing", AgentRole.CROSS_REFERENCING,
        {"invoice_number": "INV-2026-0142", "vendor": "Acme Supplies Ltd", "po_number": "PO-7781"},
        "purchase order PO-7781 Acme Supplies Ltd invoice"),
    "prompt_regression_test": (
        "test_generation", AgentRole.TEST_GENERATION,
        {"prompt_name": "support-ticket-triage"},
        "support-ticket-triage prompt evaluation test cases"),
}


class MemoryPersister:
    """The StatePersister calls the Orchestrator makes, kept in memory."""

    def __init__(self) -> None:
        self.states: dict[str, dict] = {}
        self.inputs: dict[str, dict] = {}
        self.documents: dict[str, dict] = {}

    async def create(self, state, input_params) -> None:
        self.states[state["workflow_id"]] = dict(state)
        self.inputs[state["workflow_id"]] = dict(input_params)

    async def save(self, state) -> None:
        self.states[state["workflow_id"]] = dict(state)

    async def load(self, workflow_id):
        state = self.states.get(workflow_id)
        return dict(state) if state is not None else None

    async def load_input_parameters(self, workflow_id):
        return self.inputs.get(workflow_id)

    async def save_output_document(self, workflow_id, document) -> None:
        self.documents[workflow_id] = document


class Team1aStandIn:
    """Answers like Team 1a's Search API and records every request; can be told to fail."""

    def __init__(self, failing: bool = False) -> None:
        self.failing = failing
        self.requests: list[dict] = []
        self._answer = mock_search_transport("/api/v1/search").handler

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        if self.failing:
            return httpx.Response(503, json={"detail": "unavailable"})
        return self._answer(request)


async def no_wait(_seconds: float) -> None:
    return None


async def run(workflow_type: str, params: dict, api: Team1aStandIn | None = None,
              approved: bool = True, with_tools: bool = True):
    """Run a workflow to its end; return (state, document, events, api)."""
    api = api or Team1aStandIn()
    context_store = InMemoryContextStore()
    tools = None
    if with_tools:
        tools = ToolRegistry()
        register_search_tool(tools, SearchAPIClient(
            base_url="https://team-1a.trycloudflare.com/api/v1",
            context_store=context_store,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(api.handle)),
            sleep=no_wait,
        ))
    registry = AgentRegistry()
    for role, agent in default_agents(approved=approved).items():
        registry.register(role, agent)
    persister, emitter = MemoryPersister(), InMemoryEventEmitter()
    orch = Orchestrator(
        agent_registry=registry,
        tool_registry=tools,
        context_store=context_store,
        state_persister=persister,
        event_emitter=emitter,
        loop_engine=AgentLoopEngine(tool_registry=tools, event_emitter=emitter),
        document_builders={t: m.build_output_document for t, m in WORKFLOW_MODULES.items()},
    )
    for definition in all_workflow_definitions():
        orch.register_workflow_definition(definition)
    wid = await orch.instantiate_workflow(workflow_type, params)
    state = await orch.run_workflow(wid)
    return state, persister.documents.get(wid), emitter.events, api


# --------------------------------------------------------------------------- #
# The query
# --------------------------------------------------------------------------- #
def test_query_is_built_from_the_inputs() -> None:
    template = "{item} vendor pricing and quotes"
    assert build_search_query(template, {"item": "GPU cluster"}) == "GPU cluster vendor pricing and quotes"
    assert build_search_query(template, {}) == "vendor pricing and quotes"
    assert build_search_query("purchase order {po_number} {vendor} invoice", {"po_number": 7781}) \
        == "purchase order 7781 invoice"
    # Only strings and numbers fill a field.
    for odd in (True, None, ["GPU"], {"a": 1}):
        assert build_search_query(template, {"item": odd}) == "vendor pricing and quotes"


def test_the_callers_own_query_wins() -> None:
    template = "{item} vendor pricing and quotes"
    assert build_search_query(template, {"query": "  data   retention\npolicy ", "item": "GPU"}) \
        == "data retention policy"
    assert build_search_query(template, {"query": "   ", "item": "GPU"}) == "GPU vendor pricing and quotes"
    assert build_search_query(template, {"query": 42}) == "vendor pricing and quotes"
    assert len(build_search_query(template, {"query": "x" * 1000})) == MAX_QUERY_LENGTH


@given(params=st.dictionaries(
    st.sampled_from(["query", "item", "vendor", "search_filters", "other"]),
    st.recursive(st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(),
                 lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner, max_size=3),
                 max_leaves=6),
    max_size=5))
@hyp_settings(max_examples=60, deadline=None)
@pytest.mark.asyncio
async def test_any_inputs_give_a_valid_search_request(params: dict) -> None:
    """Whatever the caller sends, the step asks for a non-empty, valid search."""
    agent = SearchingStubAgent(AgentRole.RESEARCH, {"k": 1}, "r", "{item} vendor pricing")
    output = await agent.execute(TaskPayload(
        workflow_id="w", step_id="research", task_type="t",
        agent_role=AgentRole.RESEARCH, input_parameters=params))
    assert output.action == "search_api" and output.should_terminate
    tool_input = output.result["tool_input"]
    Draft202012Validator(_search_input_schema()).validate(tool_input)
    assert tool_input["query"].strip()
    assert output.result["k"] == 1


def _search_input_schema() -> dict:
    from orchestrator.tools import SEARCH_TOOL
    return SEARCH_TOOL.input_schema


# --------------------------------------------------------------------------- #
# Every workflow searches once, on its information-gathering step
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("workflow_type", list(CASES))
@pytest.mark.asyncio
async def test_each_workflow_searches_with_its_inputs(workflow_type: str) -> None:
    node, role, params, query = CASES[workflow_type]
    state, document, events, api = await run(workflow_type, params)

    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert [r["query"] for r in api.requests] == [query]
    # Sent with the workflow's context summary (Req 6.4): empty on a first step, the
    # extracted invoice data when cross-referencing follows data extraction.
    context = api.requests[0]["context"]
    if workflow_type == "invoice_verification":
        assert "extracted_data" in context
    else:
        assert context == ""

    tool_events = [e for e in events if e.event_type in (
        MonitoringEventType.TOOL_INVOKED, MonitoringEventType.TOOL_RESULT_RECEIVED)]
    assert [(e.event_type, e.payload["agent_role"], e.payload["step_id"]) for e in tool_events] == [
        (MonitoringEventType.TOOL_INVOKED, role.value, node),
        (MonitoringEventType.TOOL_RESULT_RECEIVED, role.value, node),
    ]
    assert tool_events[1].payload["success"] is True

    Draft202012Validator(output_schema_for(workflow_type)).validate(document)
    assert document["search"] == {"query": query, "status": "ok", "total_count": 2}
    expected = mock_results(query)
    assert [e["document_id"] for e in document["supporting_evidence"]] == \
        [r["document_id"] for r in expected]
    first = document["supporting_evidence"][0]
    assert first["excerpt"] == expected[0]["chunk_text"]
    assert first["title"] == expected[0]["source_metadata"]["title"]
    assert first["source_type"] == "wiki" and first["relevance_score"] == 0.92
    # The step's own fixed fields are unchanged.
    assert state["agent_outputs"][node]["tool_input"] == {"query": query}


@pytest.mark.asyncio
async def test_different_inputs_give_different_evidence() -> None:
    _s, gpu, _e, _a = await run("procurement_justification", {"item": "GPU cluster"})
    _s, chairs, _e, _a = await run("procurement_justification", {"item": "office chairs"})
    assert gpu["search"]["query"] != chairs["search"]["query"]
    assert {e["document_id"] for e in gpu["supporting_evidence"]}.isdisjoint(
        e["document_id"] for e in chairs["supporting_evidence"])
    # Everything else in the report is as before.
    assert {k: v for k, v in gpu.items() if k not in ("search", "supporting_evidence")} == \
        {k: v for k, v in chairs.items() if k not in ("search", "supporting_evidence")}


@pytest.mark.asyncio
async def test_search_filters_and_an_explicit_query_are_forwarded() -> None:
    filters = {"source_type": "wiki", "date_from": "2026-01-01T00:00:00Z"}
    _s, document, _e, api = await run("vendor_onboarding", {
        "vendor_name": "Acme", "query": "vendor data retention rules", "search_filters": filters})
    assert api.requests[0]["query"] == "vendor data retention rules"
    assert api.requests[0]["filters"] == filters
    assert document["search"]["query"] == "vendor data retention rules"


@pytest.mark.asyncio
async def test_a_loop_back_repeats_the_search_from_the_cache() -> None:
    """Research runs three times before the loop limit; Team 1a is asked once (Req 6.5)."""
    state, _d, events, api = await run("procurement_justification", {"item": "GPU cluster"},
                                       approved=False)
    assert state["status"] == WorkflowStatus.FAILED.value      # the loop limit, as before
    research_runs = [e for e in events if e.event_type == MonitoringEventType.AGENT_STARTED
                     and e.payload["node"] == "research"]
    assert len(research_runs) == 3
    assert len(api.requests) == 1


# --------------------------------------------------------------------------- #
# A search that cannot run never fails the workflow
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("workflow_type", list(CASES))
@pytest.mark.asyncio
async def test_team_1a_down_still_completes_the_workflow(workflow_type: str) -> None:
    _node, _role, params, query = CASES[workflow_type]
    state, document, events, api = await run(workflow_type, params, api=Team1aStandIn(failing=True))

    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert len(api.requests) == 4                               # 1 + 3 retries (Req 6.3)
    Draft202012Validator(output_schema_for(workflow_type)).validate(document)
    assert document["search"]["status"] == "failed"
    assert document["search"]["query"] == query
    assert "4 attempts" in document["search"]["error"]
    assert document["supporting_evidence"] == []
    received = [e for e in events if e.event_type == MonitoringEventType.TOOL_RESULT_RECEIVED]
    assert received[0].payload["success"] is False


@pytest.mark.asyncio
async def test_without_a_search_tool_the_step_still_completes() -> None:
    state, document, events, _api = await run("invoice_verification", {"po_number": "PO-1"},
                                              with_tools=False)
    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert document["search"] == {"query": "purchase order PO-1 invoice", "status": "not_run"}
    assert document["supporting_evidence"] == []
    assert not [e for e in events if e.event_type == MonitoringEventType.TOOL_INVOKED]


@pytest.mark.asyncio
async def test_inputs_are_empty_without_a_persister() -> None:
    orch = Orchestrator(agent_registry=AgentRegistry())
    assert await orch._load_input_parameters("any") == {}


# --------------------------------------------------------------------------- #
# The document's search summary, for any step output
# --------------------------------------------------------------------------- #
JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(
        st.sampled_from(["results", "total_count", "error_type", "message", "query",
                         "chunk_text", "source_metadata", "title", "document_id", "x"]),
        inner, max_size=5),
    max_leaves=12)
SUMMARY_SCHEMA = {"type": "object", "properties": SEARCH_SCHEMA_PROPERTIES,
                  "required": ["search", "supporting_evidence"]}


@given(step_output=JSON | st.dictionaries(st.sampled_from(["tool_input", "tool_result", "x"]), JSON))
@hyp_settings(max_examples=150, deadline=None)
def test_search_evidence_is_valid_for_any_step_output(step_output) -> None:
    summary = search_evidence(step_output)
    Draft202012Validator(SUMMARY_SCHEMA).validate(summary)
    assert len(summary["supporting_evidence"]) <= 5


@pytest.mark.parametrize("workflow_type", list(CASES))
def test_every_schema_declares_the_search_fields_as_optional(workflow_type: str) -> None:
    schema = output_schema_for(workflow_type)
    for name, definition in SEARCH_SCHEMA_PROPERTIES.items():
        assert schema["properties"][name] == definition
        assert name not in schema["required"]


def test_only_a_real_count_is_reported() -> None:
    for odd in (True, "10", 2.5, None):
        summary = search_evidence({"tool_result": {"results": [], "total_count": odd}})
        assert summary["search"] == {"status": "ok"}


def test_search_evidence_keeps_the_best_five_and_shortens_excerpts() -> None:
    results = [{"chunk_text": "t" * 900, "document_id": f"d{i}", "relevance_score": 1 - i / 10,
                "source_metadata": {"title": f"T{i}", "source_type": "wiki"}} for i in range(8)]
    summary = search_evidence({"tool_input": {"query": "q"},
                               "tool_result": {"results": results, "total_count": 8}})
    assert summary["search"] == {"query": "q", "status": "ok", "total_count": 8}
    assert [e["document_id"] for e in summary["supporting_evidence"]] == ["d0", "d1", "d2", "d3", "d4"]
    assert all(len(e["excerpt"]) == 500 for e in summary["supporting_evidence"])


# --------------------------------------------------------------------------- #
# The assembled service: Team 1c sees Team 1a's results
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_the_service_returns_search_evidence_to_its_caller(env, serve) -> None:
    server = await serve()
    async with server.client() as client:
        wid = await create(client, params={"item": "GPU cluster", "amount_usd": 48000})
        assert (await wait_until_done(client, wid))["status"] == "completed"
        state = (await client.get(f"/workflows/{wid}")).json()

    (row,) = await env.fetch(
        "SELECT output_document FROM workflow_instances WHERE workflow_id = $1::uuid", wid)
    document = json.loads(row["output_document"])
    query = "GPU cluster vendor pricing and quotes"
    assert document["search"] == {"query": query, "status": "ok", "total_count": 2}
    assert [e["document_id"] for e in document["supporting_evidence"]] == \
        [r["document_id"] for r in mock_results(query)]
    assert state["agent_outputs"]["research"]["tool_result"]["total_count"] == 2
    (metric,) = await env.fetch(
        "SELECT tool_call_count FROM execution_metrics "
        "WHERE workflow_id = $1::uuid AND agent_role = 'research'", wid)
    assert metric["tool_call_count"] == 1
