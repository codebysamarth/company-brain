"""Phase 3 verification: the Tool Registry (Requirement 3, Properties 9-11).

The three correctness properties are covered by Hypothesis property tests; the
remaining tests pin the specific behaviours the design document calls out.
"""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from orchestrator.models.agent import AgentRole
from orchestrator.models.tool import ToolCategory, ToolDefinition, ToolError
from orchestrator.tools import (
    ERROR_EXECUTION,
    ERROR_UNAVAILABLE,
    ERROR_VALIDATION,
    ToolRegistry,
)

# The tool definition given verbatim in the design document's interface section.
SEARCH_TOOL = ToolDefinition(
    name="search_api",
    description="Query the unified search API from Team 1a",
    category=ToolCategory.SEARCH,
    input_schema={
        "type": "object",
        "properties": {"query": {"type": "string"}, "filters": {"type": "object"}},
        "required": ["query"],
    },
    output_schema={
        "type": "object",
        "properties": {
            "results": {"type": "array"},
            "total_count": {"type": "integer"},
        },
    },
    retryable=True,
)


def make_tool(name: str = "t", **overrides) -> ToolDefinition:
    base = dict(
        name=name,
        description=f"description for {name}",
        category=ToolCategory.DATABASE,
        input_schema={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        },
        output_schema={"type": "object"},
    )
    base.update(overrides)
    return ToolDefinition(**base)


# --------------------------------------------------------------------------- #
# Property 9 - registry completeness
# --------------------------------------------------------------------------- #
@given(
    name=st.text(min_size=1, max_size=40).filter(lambda s: s.strip()),
    description=st.text(min_size=1, max_size=80).filter(lambda s: s.strip()),
    category=st.sampled_from(list(ToolCategory)),
    retryable=st.booleans(),
)
@settings(max_examples=60, deadline=None)
def test_property_9_registered_tool_returns_all_required_fields(
    name: str, description: str, category: ToolCategory, retryable: bool
) -> None:
    """Retrieving a registered tool returns name, description and both schemas."""
    registry = ToolRegistry()
    tool = ToolDefinition(
        name=name,
        description=description,
        category=category,
        input_schema={"type": "object", "properties": {"a": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"b": {"type": "integer"}}},
        retryable=retryable,
    )
    registry.register(tool)

    fetched = registry.get(name)

    assert fetched is not None
    assert fetched.name == name
    assert fetched.description == description
    assert fetched.input_schema
    assert fetched.output_schema
    assert fetched.category is category
    assert fetched.retryable is retryable


def test_get_returns_none_for_unregistered_tool() -> None:
    assert ToolRegistry().get("nope") is None


# --------------------------------------------------------------------------- #
# Property 10 - input schema validation, before execution
# --------------------------------------------------------------------------- #
@given(query=st.text(min_size=1, max_size=50))
@settings(max_examples=50, deadline=None)
@pytest.mark.asyncio
async def test_property_10_conforming_input_proceeds(query: str) -> None:
    """Inputs that satisfy the schema reach the implementation."""
    registry = ToolRegistry()
    seen: list[dict] = []

    async def handler(**kwargs):
        seen.append(kwargs)
        return {"ok": True}

    registry.register(make_tool(), handler=handler)
    result = await registry.invoke("t", {"q": query})

    assert result == {"ok": True}
    assert seen == [{"q": query}]


@given(
    bad_input=st.one_of(
        st.just({}),                                   # missing required property
        st.just({"q": 123}),                           # wrong type
        st.just({"q": None}),
        st.just({"q": ["not", "a", "string"]}),
        st.just({"other": "value"}),
    )
)
@settings(max_examples=40, deadline=None)
@pytest.mark.asyncio
async def test_property_10_non_conforming_input_rejected_before_execution(
    bad_input: dict,
) -> None:
    """Invalid inputs are rejected and the implementation is never called."""
    registry = ToolRegistry()
    calls: list[dict] = []

    async def handler(**kwargs):
        calls.append(kwargs)
        return {"ok": True}

    registry.register(make_tool(), handler=handler)
    result = await registry.invoke("t", bad_input)

    assert isinstance(result, ToolError)
    assert result.error_type == ERROR_VALIDATION
    assert result.retryable is False
    # The part of the property that matters: rejection happened before execution.
    assert calls == []


def test_validate_input_matches_schema() -> None:
    registry = ToolRegistry()
    registry.register(make_tool())

    assert registry.validate_input("t", {"q": "hello"}) is True
    assert registry.validate_input("t", {}) is False
    assert registry.validate_input("t", {"q": 5}) is False


def test_validate_input_returns_false_for_unknown_tool() -> None:
    """Unknown tools answer False rather than raising."""
    assert ToolRegistry().validate_input("missing", {"q": "x"}) is False


# --------------------------------------------------------------------------- #
# Property 11 - structured error completeness
# --------------------------------------------------------------------------- #
def _assert_well_formed(error: ToolError) -> None:
    assert set(error.model_fields) == {"error_type", "message", "retryable"}
    assert isinstance(error.error_type, str) and error.error_type.strip()
    assert isinstance(error.message, str) and error.message.strip()
    assert isinstance(error.retryable, bool)


@given(
    scenario=st.sampled_from(["unknown_tool", "bad_input", "no_handler", "raises"]),
    retryable=st.booleans(),
)
@settings(max_examples=40, deadline=None)
@pytest.mark.asyncio
async def test_property_11_every_error_path_is_well_formed(
    scenario: str, retryable: bool
) -> None:
    """Every failure mode returns exactly three populated fields."""
    registry = ToolRegistry()

    if scenario == "unknown_tool":
        result = await registry.invoke("absent", {"q": "x"})
    elif scenario == "bad_input":
        registry.register(make_tool(retryable=retryable), handler=lambda **k: {})
        result = await registry.invoke("t", {})
    elif scenario == "no_handler":
        registry.register(make_tool(retryable=retryable))
        result = await registry.invoke("t", {"q": "x"})
    else:
        def boom(**kwargs):
            raise RuntimeError("tool blew up")

        registry.register(make_tool(retryable=retryable), handler=boom)
        result = await registry.invoke("t", {"q": "x"})

    assert isinstance(result, ToolError)
    _assert_well_formed(result)


@pytest.mark.asyncio
async def test_unknown_tool_is_unavailable_and_not_retryable() -> None:
    result = await ToolRegistry().invoke("absent", {})
    assert isinstance(result, ToolError)
    assert result.error_type == ERROR_UNAVAILABLE
    assert result.retryable is False


@pytest.mark.asyncio
async def test_tool_without_handler_is_unavailable() -> None:
    registry = ToolRegistry()
    registry.register(make_tool())
    result = await registry.invoke("t", {"q": "x"})

    assert isinstance(result, ToolError)
    assert result.error_type == ERROR_UNAVAILABLE
    assert result.retryable is False


@pytest.mark.asyncio
@pytest.mark.parametrize("retryable", [True, False])
async def test_execution_error_follows_the_tools_retryable_flag(retryable: bool) -> None:
    """The document's error table: retryability comes from the tool's configuration."""
    registry = ToolRegistry()

    def boom(**kwargs):
        raise ValueError("upstream exploded")

    registry.register(make_tool(retryable=retryable), handler=boom)
    result = await registry.invoke("t", {"q": "x"})

    assert isinstance(result, ToolError)
    assert result.error_type == ERROR_EXECUTION
    assert result.retryable is retryable
    assert "upstream exploded" in result.message


# --------------------------------------------------------------------------- #
# Requirement 3.4 / 3.5 - categories and hot registration
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("category", list(ToolCategory))
def test_all_four_documented_categories_are_registrable(category: ToolCategory) -> None:
    registry = ToolRegistry()
    registry.register(make_tool(name=category.value, category=category))
    assert registry.get(category.value).category is category


@pytest.mark.asyncio
async def test_newly_registered_tool_is_immediately_invocable() -> None:
    """Requirement 3.5: no restart needed for a new tool to become available."""
    registry = ToolRegistry()
    assert isinstance(await registry.invoke("t", {"q": "x"}), ToolError)

    registry.register(make_tool(), handler=lambda **k: {"ok": True})

    assert "t" in registry
    assert await registry.invoke("t", {"q": "x"}) == {"ok": True}


@pytest.mark.asyncio
async def test_reregistration_replaces_definition_handler_and_validator() -> None:
    registry = ToolRegistry()
    registry.register(make_tool(description="first"), handler=lambda **k: {"v": 1})
    assert await registry.invoke("t", {"q": "x"}) == {"v": 1}

    registry.register(
        make_tool(
            description="second",
            input_schema={
                "type": "object",
                "properties": {"n": {"type": "integer"}},
                "required": ["n"],
            },
        ),
        handler=lambda **k: {"v": 2},
    )

    assert registry.get("t").description == "second"
    # Old schema no longer applies; the new one does.
    assert registry.validate_input("t", {"q": "x"}) is False
    assert await registry.invoke("t", {"n": 7}) == {"v": 2}


def test_registering_an_invalid_json_schema_is_rejected() -> None:
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="invalid input_schema"):
        registry.register(make_tool(input_schema={"type": "not_a_real_type"}))
    assert registry.get("t") is None


def test_unregister_removes_the_tool() -> None:
    registry = ToolRegistry()
    registry.register(make_tool())
    assert registry.unregister("t") is True
    assert registry.get("t") is None
    assert registry.unregister("t") is False


# --------------------------------------------------------------------------- #
# Role scoping
# --------------------------------------------------------------------------- #
def test_unscoped_tools_are_available_to_every_agent() -> None:
    """Requirement 6.1 registers the Search tool for all Specialized_Agents."""
    registry = ToolRegistry()
    registry.register(SEARCH_TOOL)

    for role in AgentRole:
        assert [t.name for t in registry.list_tools_for_agent(role)] == ["search_api"]


def test_scoped_tools_reach_only_their_roles() -> None:
    registry = ToolRegistry()
    registry.register(SEARCH_TOOL)  # unscoped: everyone
    registry.register(
        make_tool(name="docgen", category=ToolCategory.DOCUMENT_GENERATION),
        roles=[AgentRole.DOCUMENT_GENERATION],
    )

    docgen = {t.name for t in registry.list_tools_for_agent(AgentRole.DOCUMENT_GENERATION)}
    research = {t.name for t in registry.list_tools_for_agent(AgentRole.RESEARCH)}

    assert docgen == {"search_api", "docgen"}
    assert research == {"search_api"}


def test_list_tools_returns_everything_registered() -> None:
    registry = ToolRegistry()
    registry.register(SEARCH_TOOL)
    registry.register(make_tool(name="db"))

    assert {t.name for t in registry.list_tools()} == {"search_api", "db"}
    assert len(registry) == 2


# --------------------------------------------------------------------------- #
# The documented search_api example, end to end
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_documented_search_tool_round_trip() -> None:
    registry = ToolRegistry()

    async def search(query: str, filters: dict | None = None):
        return {"results": [{"title": query}], "total_count": 1}

    registry.register(SEARCH_TOOL, handler=search)

    ok = await registry.invoke("search_api", {"query": "gpu vendor pricing"})
    assert ok == {"results": [{"title": "gpu vendor pricing"}], "total_count": 1}

    # 'query' is required by the documented schema.
    rejected = await registry.invoke("search_api", {"filters": {}})
    assert isinstance(rejected, ToolError)
    assert rejected.error_type == ERROR_VALIDATION


@pytest.mark.asyncio
async def test_invocation_context_reaches_handlers_that_declare_it() -> None:
    registry = ToolRegistry()
    seen: list = []

    async def handler(q: str, tool_context=None):
        seen.append(tool_context)
        return {"ok": True}

    registry.register(make_tool(), handler=handler)
    await registry.invoke("t", {"q": "x"}, tool_context={"workflow_id": "wf-1"})
    await registry.invoke("t", {"q": "x"})

    assert seen == [{"workflow_id": "wf-1"}, None]


@pytest.mark.asyncio
async def test_invocation_context_is_not_forced_on_other_handlers() -> None:
    """Handlers that do not ask for it receive exactly the validated input."""
    registry = ToolRegistry()
    seen: list[dict] = []
    registry.register(make_tool(), handler=lambda **kwargs: seen.append(kwargs) or {})

    await registry.invoke("t", {"q": "x"}, tool_context={"workflow_id": "wf-1"})

    assert seen == [{"q": "x"}]


@pytest.mark.asyncio
async def test_sync_and_async_handlers_both_work() -> None:
    registry = ToolRegistry()
    registry.register(make_tool(name="sync"), handler=lambda **k: {"kind": "sync"})

    async def ahandler(**kwargs):
        return {"kind": "async"}

    registry.register(make_tool(name="async"), handler=ahandler)

    assert await registry.invoke("sync", {"q": "x"}) == {"kind": "sync"}
    assert await registry.invoke("async", {"q": "x"}) == {"kind": "async"}
