"""Phase 8 verification: Search API integration (Requirement 6, Properties 19-21).

The Search API is reached through an httpx mock transport that counts calls and can be
told to fail, and the client's backoff sleep is injected, so retries are verified exactly
and without waiting. The caching tests use the live Redis instance (skipped when it is not
reachable); everything else needs no datastore.
"""
import uuid

import httpx
import orjson
import pytest
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from orchestrator.agents import AgentLoopEngine, ScriptedAgent
from orchestrator.context import summarize_context
from orchestrator.core import AgentRegistry, InMemoryEventEmitter, Orchestrator
from orchestrator.models.agent import AgentOutput, AgentRole
from orchestrator.models.tool import ToolError
from orchestrator.models.workflow import WorkflowStatus
from orchestrator.tools import (
    ERROR_UNAVAILABLE,
    ERROR_VALIDATION,
    SEARCH_TOOL,
    SearchAPIClient,
    ToolRegistry,
    build_search_client,
    mock_search_transport,
    query_hash,
    register_search_tool,
)
from orchestrator.workflows import all_workflow_definitions, output_schema_for, procurement
from orchestrator.workflows.agents import default_agents

RESULT = {"results": [{"title": "GPU price list"}], "total_count": 1}


class FakeSearchAPI:
    """A Search API that fails a set number of times, then answers."""

    def __init__(self, failures: int = 0, mode: str = "status_503") -> None:
        self.failures = failures
        self.mode = mode
        self.requests: list[dict] = []
        self.headers: list[httpx.Headers] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(orjson.loads(request.content))
        self.headers.append(request.headers)
        if len(self.requests) <= self.failures:
            if self.mode == "connect":
                raise httpx.ConnectError("connection refused", request=request)
            if self.mode == "bad_json":
                return httpx.Response(200, content=b"<html>not json</html>")
            status = 500 if self.mode == "status_500" else 503
            return httpx.Response(status, json={"error": "unavailable"})
        return httpx.Response(200, json=RESULT)

    @property
    def calls(self) -> int:
        return len(self.requests)


class Waits:
    """Records backoff waits instead of sleeping."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def make_client(api: FakeSearchAPI, context_store=None, **kwargs) -> tuple[SearchAPIClient, Waits]:
    waits = Waits()
    client = SearchAPIClient(
        base_url="http://search.test",
        context_store=context_store,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(api.handle)),
        sleep=waits,
        **kwargs,
    )
    return client, waits


# --------------------------------------------------------------------------- #
# Property 19 - retry with exponential backoff
# --------------------------------------------------------------------------- #
def test_client_uses_the_documented_retry_budget() -> None:
    client, _ = make_client(FakeSearchAPI())
    assert client.max_retries == 3      # Requirement 6.3
    assert client.max_attempts == 4     # the first call plus three retries


@given(
    failures=st.integers(min_value=0, max_value=3),
    mode=st.sampled_from(["status_503", "status_500", "connect", "bad_json"]),
)
@hyp_settings(max_examples=40, deadline=None)
@pytest.mark.asyncio
async def test_property_19_failures_are_retried_with_growing_waits(
    failures: int, mode: str
) -> None:
    """Up to three failures are absorbed by retries; waits double each time."""
    api = FakeSearchAPI(failures=failures, mode=mode)
    client, waits = make_client(api)

    result = await client.search("gpu vendor pricing")

    assert result == RESULT
    assert api.calls == failures + 1
    assert waits.waits == [1, 2, 4][:failures]


@given(mode=st.sampled_from(["status_503", "status_500", "connect", "bad_json"]))
@hyp_settings(max_examples=20, deadline=None)
@pytest.mark.asyncio
async def test_property_19_exhausted_retries_return_a_structured_failure(mode: str) -> None:
    """Exactly three retries, then a non-retryable error for the agent - not an exception."""
    api = FakeSearchAPI(failures=99, mode=mode)
    client, waits = make_client(api)

    result = await client.search("gpu vendor pricing")

    assert api.calls == 4
    assert waits.waits == [1, 2, 4]
    assert isinstance(result, ToolError)
    assert result.error_type == ERROR_UNAVAILABLE
    assert result.retryable is False
    assert "4 attempts" in result.message


@pytest.mark.asyncio
async def test_api_key_is_sent_as_a_bearer_token_when_configured() -> None:
    api = FakeSearchAPI()
    client, _ = make_client(api, api_key="team-1a-key")
    await client.search("q")
    assert api.headers[0]["authorization"] == "Bearer team-1a-key"

    api = FakeSearchAPI()
    client, _ = make_client(api, api_key="")
    await client.search("q")
    assert "authorization" not in api.headers[0]


# --------------------------------------------------------------------------- #
# Property 20 - search query context enrichment
# --------------------------------------------------------------------------- #
CONTEXTS = st.dictionaries(
    st.text(min_size=1, max_size=12),
    st.dictionaries(st.text(min_size=1, max_size=8), st.integers(), max_size=3),
    max_size=5,
)


@given(query=st.text(min_size=1, max_size=40), context=CONTEXTS)
@hyp_settings(max_examples=40, deadline=None)
@pytest.mark.asyncio
async def test_property_20_request_carries_the_context_summary(
    query: str, context: dict
) -> None:
    """The query is forwarded together with the workflow's context summary."""
    api = FakeSearchAPI()
    client, _ = make_client(api)

    await client.handle(query, tool_context={"workflow_id": None, "context": context})

    assert api.requests == [{"query": query, "context": summarize_context(context)}]


@pytest.mark.asyncio
async def test_filters_are_forwarded_with_the_query() -> None:
    api = FakeSearchAPI()
    client, _ = make_client(api)

    await client.search("laptops", context_summary="s", filters={"region": "EU"})

    assert api.requests[0] == {"query": "laptops", "context": "s", "filters": {"region": "EU"}}


def test_context_summary_is_deterministic_and_bounded() -> None:
    a = {"research": {"vendor": "A", "cost": 1}, "analysis": {"approved": True}}
    b = {"analysis": {"approved": True}, "research": {"cost": 1, "vendor": "A"}}
    assert summarize_context(a) == summarize_context(b)
    assert summarize_context({}) == ""

    big = {"research": {"text": "x" * 10_000}}
    summary = summarize_context(big)
    assert len(summary) <= 2000 + len("...[summarized]")
    assert summary.endswith("...[summarized]")


# --------------------------------------------------------------------------- #
# Property 21 - search result caching idempotence (live Redis)
# --------------------------------------------------------------------------- #
def test_query_hash_is_stable_and_covers_filters() -> None:
    assert query_hash("q") == query_hash("q")
    assert query_hash("q", {"a": 1, "b": 2}) == query_hash("q", {"b": 2, "a": 1})
    assert query_hash("q") != query_hash("q", {"region": "EU"})
    assert query_hash("q") != query_hash("Q")


@given(query=st.text(min_size=1, max_size=40))
@hyp_settings(
    max_examples=20,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@pytest.mark.asyncio
async def test_property_21_repeated_query_is_served_from_the_cache(
    store, workflow_id, redis_client, query: str
) -> None:
    """The second identical query makes no API call and returns the identical result."""
    await redis_client.delete(f"search:{workflow_id}:{query_hash(query)}")
    api = FakeSearchAPI()
    client, _ = make_client(api, context_store=store)

    first = await client.search(query, workflow_id=workflow_id)
    second = await client.search(query, workflow_id=workflow_id)

    assert api.calls == 1
    assert second == first == RESULT


@pytest.mark.asyncio
async def test_cache_is_kept_per_workflow(store, workflow_id, redis_client) -> None:
    other = str(uuid.uuid4())
    api = FakeSearchAPI()
    client, _ = make_client(api, context_store=store)
    try:
        await client.search("gpu", workflow_id=workflow_id)
        await client.search("gpu", workflow_id=other)
        assert api.calls == 2
    finally:
        await redis_client.delete(
            f"search:{other}:{query_hash('gpu')}", f"searchkeys:{other}"
        )


@pytest.mark.asyncio
async def test_different_filters_are_separate_queries(store, workflow_id) -> None:
    api = FakeSearchAPI()
    client, _ = make_client(api, context_store=store)

    await client.search("gpu", workflow_id=workflow_id)
    await client.search("gpu", workflow_id=workflow_id, filters={"region": "EU"})
    await client.search("gpu", workflow_id=workflow_id, filters={"region": "EU"})

    assert api.calls == 2


@pytest.mark.asyncio
async def test_failures_are_not_cached(store, workflow_id) -> None:
    failing = FakeSearchAPI(failures=99)
    client, _ = make_client(failing, context_store=store)
    assert isinstance(await client.search("gpu", workflow_id=workflow_id), ToolError)

    healthy = FakeSearchAPI()
    client, _ = make_client(healthy, context_store=store)
    assert await client.search("gpu", workflow_id=workflow_id) == RESULT
    assert healthy.calls == 1


@pytest.mark.asyncio
async def test_completing_the_workflow_clears_its_search_cache(
    store, workflow_id, redis_client
) -> None:
    api = FakeSearchAPI()
    client, _ = make_client(api, context_store=store)
    await client.search("gpu", workflow_id=workflow_id)
    assert await redis_client.exists(f"search:{workflow_id}:{query_hash('gpu')}")

    await store.mark_workflow_complete(workflow_id)

    assert not await redis_client.exists(f"search:{workflow_id}:{query_hash('gpu')}")
    assert not await redis_client.exists(f"searchkeys:{workflow_id}")


# --------------------------------------------------------------------------- #
# Requirement 6.1 / 6.2 - registered as a tool for every agent
# --------------------------------------------------------------------------- #
def test_search_tool_is_the_documented_definition() -> None:
    assert SEARCH_TOOL.name == "search_api"
    assert SEARCH_TOOL.category.value == "search"
    assert SEARCH_TOOL.input_schema["required"] == ["query"]
    assert set(SEARCH_TOOL.output_schema["properties"]) == {"results", "total_count"}


def test_search_tool_is_available_to_every_agent() -> None:
    registry = ToolRegistry()
    client, _ = make_client(FakeSearchAPI())
    register_search_tool(registry, client)

    for role in AgentRole:
        assert "search_api" in {t.name for t in registry.list_tools_for_agent(role)}


@pytest.mark.asyncio
async def test_invalid_search_input_never_reaches_the_api() -> None:
    api = FakeSearchAPI()
    client, _ = make_client(api)
    registry = ToolRegistry()
    register_search_tool(registry, client)

    result = await registry.invoke("search_api", {"filters": {}})

    assert isinstance(result, ToolError) and result.error_type == ERROR_VALIDATION
    assert api.calls == 0


@pytest.mark.asyncio
async def test_agents_cannot_supply_their_own_invocation_context() -> None:
    """The workflow context comes from the loop, never from the agent's tool input."""
    api = FakeSearchAPI()
    client, _ = make_client(api)
    registry = ToolRegistry()
    register_search_tool(registry, client)

    await registry.invoke(
        "search_api",
        {"query": "q", "tool_context": {"workflow_id": "x", "context": {"forged": 1}}},
        tool_context={"workflow_id": None, "context": {}},
    )

    assert api.requests[0]["context"] == ""


@pytest.mark.asyncio
async def test_configured_mock_answers_with_the_documented_shape() -> None:
    client = build_search_client()
    result = await client.search("vendor onboarding policy")
    await client.aclose()

    Draft202012Validator(SEARCH_TOOL.output_schema).validate(result)
    assert result["total_count"] == len(result["results"]) == 2

    async with httpx.AsyncClient(transport=mock_search_transport()) as raw:
        assert (await raw.post("http://x/search", json={"query": ""})).status_code == 400


# --------------------------------------------------------------------------- #
# End to end through the orchestrator (Gate B: driven to completion in-process)
# --------------------------------------------------------------------------- #
class InMemoryContextStore:
    """Context Store stand-in: agent outputs and search cache, no datastore."""

    def __init__(self) -> None:
        self.entries: dict[str, dict] = {}
        self.search_cache: dict[tuple[str, str], dict] = {}

    async def get_context(self, workflow_id: str) -> dict:
        return dict(self.entries.get(workflow_id, {}))

    async def store_agent_output(self, workflow_id, step_id, output) -> None:
        self.entries.setdefault(workflow_id, {})[step_id] = output

    async def mark_workflow_complete(self, workflow_id) -> None:
        self.entries.pop(workflow_id, None)

    async def get_cached_search(self, workflow_id, key):
        return self.search_cache.get((workflow_id, key))

    async def cache_search_result(self, workflow_id, key, result) -> None:
        self.search_cache[(workflow_id, key)] = result


def searching_analysis_agent() -> ScriptedAgent:
    """Searches once with the workflow's context, then approves."""
    return ScriptedAgent(
        AgentRole.ANALYSIS,
        [
            AgentOutput(
                result={"tool_input": {"query": "GPU cluster market pricing"}},
                reasoning="Check market pricing before approving",
                action="search_api",
            ),
            AgentOutput(
                result={"approved": True, "cost_analysis": {"lowest_cost": 48000}},
                reasoning="Quotes are in line with the market",
                action="respond",
                should_terminate=True,
            ),
        ],
        available_tools=["search_api"],
    )


@pytest.mark.asyncio
async def test_workflow_runs_to_completion_with_an_agent_using_search() -> None:
    api = FakeSearchAPI()
    context_store = InMemoryContextStore()
    client, _ = make_client(api, context_store=context_store)
    tools = ToolRegistry()
    register_search_tool(tools, client)

    agents = AgentRegistry()
    for role, agent in default_agents().items():
        agents.register(role, agent)
    agents.register(AgentRole.ANALYSIS, searching_analysis_agent())

    emitter = InMemoryEventEmitter()
    orch = Orchestrator(
        agent_registry=agents,
        tool_registry=tools,
        context_store=context_store,
        event_emitter=emitter,
        loop_engine=AgentLoopEngine(tool_registry=tools),
        document_builders={procurement.WORKFLOW_TYPE: procurement.build_output_document},
    )
    for definition in all_workflow_definitions():
        orch.register_workflow_definition(definition)

    workflow_id = await orch.instantiate_workflow(procurement.WORKFLOW_TYPE, {})
    state = {
        "workflow_id": workflow_id,
        "workflow_type": procurement.WORKFLOW_TYPE,
        "workflow_version": procurement.VERSION,
        "current_node": "research",
        "status": WorkflowStatus.RUNNING.value,
        "context": {},
        "agent_outputs": {},
        "step_count": 0,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    for _ in range(6):
        node = state["current_node"]
        research_context = await context_store.get_context(workflow_id)
        state = await orch.execute_node(workflow_id, node, state)
        if node == "analysis":
            context_at_analysis = research_context
        state = await orch.transition_state(
            workflow_id, state, state["agent_outputs"].get(node, {})
        )
        if state["status"] != WorkflowStatus.RUNNING.value:
            break

    assert state["status"] == WorkflowStatus.COMPLETED.value
    # The research step searched first, at the start of the workflow (no context yet)...
    assert api.calls == 2
    assert api.requests[0]["query"] == "vendor pricing and quotes"
    assert api.requests[0]["context"] == ""
    # ...then the analysis agent's search went out once, enriched with the research output.
    assert api.requests[1]["query"] == "GPU cluster market pricing"
    assert api.requests[1]["context"] == summarize_context(context_at_analysis)
    assert "vendor_comparison" in api.requests[1]["context"]
    # ...and its result was cached for the rest of the workflow.
    assert context_store.search_cache[
        (workflow_id, query_hash("GPU cluster market pricing"))
    ] == RESULT

    document = emitter.events[-1].payload["output_document"]
    Draft202012Validator(output_schema_for(procurement.WORKFLOW_TYPE)).validate(document)
