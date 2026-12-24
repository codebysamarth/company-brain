"""Shared workflow construction (Phase 7).

Each business workflow is described once as a ``WorkflowGraph`` - the structure the
Orchestrator evaluates to route between steps - and compiled from that same description
into a LangGraph ``StateGraph`` (Requirement 2.1). Building both from one source keeps
them from drifting apart, which is what Property 5 checks.
"""
from __future__ import annotations

from typing import Any, Callable

from langgraph.graph import END as LANGGRAPH_END
from langgraph.graph import StateGraph

from orchestrator.core.graph import END, WorkflowGraph
from orchestrator.models.workflow import WorkflowDefinition, WorkflowState

# Builds the structured document a completed workflow produces (Requirement 9.5).
DocumentBuilder = Callable[[dict[str, Any]], dict[str, Any]]

# What a document reports about the step that searched Team 1a's knowledge base.
# Optional in every output schema, so a document without them still conforms.
SEARCH_STATUSES = ("ok", "failed", "not_run")
SEARCH_SCHEMA_PROPERTIES: dict[str, Any] = {
    "search": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "status": {"enum": list(SEARCH_STATUSES)},
            "total_count": {"type": "integer"},
            "error": {"type": "string"},
        },
        "required": ["status"],
    },
    "supporting_evidence": {"type": "array", "items": {"type": "object"}},
}
MAX_EVIDENCE = 5
EXCERPT_LENGTH = 500


def search_evidence(step_output: Any) -> dict[str, Any]:
    """The ``search`` summary and ``supporting_evidence`` for a document.

    ``step_output`` is the searching step's output: its ``tool_input`` (the query sent)
    and the ``tool_result`` the agent loop added - Team 1a's response, or the structured
    error left after the retries. Anything else, or nothing, reads as "not run".
    """
    output = step_output if isinstance(step_output, dict) else {}
    tool_input = output.get("tool_input")
    query = tool_input.get("query") if isinstance(tool_input, dict) else None
    search: dict[str, Any] = {"status": "not_run"}
    if isinstance(query, str):
        search["query"] = query

    result = output.get("tool_result")
    evidence: list[dict[str, Any]] = []
    if not isinstance(result, dict):
        return {"search": search, "supporting_evidence": evidence}
    if "error_type" in result:
        message = result.get("message")
        search.update(status="failed", error=message if isinstance(message, str) else "search failed")
    elif isinstance(result.get("results"), list):
        search["status"] = "ok"
        total = result.get("total_count")
        if isinstance(total, int) and not isinstance(total, bool):
            search["total_count"] = total
        evidence = [
            _evidence_item(item) for item in result["results"] if isinstance(item, dict)
        ][:MAX_EVIDENCE]
    else:
        search.update(status="failed", error="unexpected search response")
    return {"search": search, "supporting_evidence": evidence}


def _evidence_item(item: dict[str, Any]) -> dict[str, Any]:
    metadata = item.get("source_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    text = item.get("chunk_text")
    entry = {
        "document_id": item.get("document_id"),
        "title": metadata.get("title"),
        "source_type": metadata.get("source_type"),
        "relevance_score": item.get("relevance_score"),
        "chunk_index": item.get("chunk_index"),
        "excerpt": text[:EXCERPT_LENGTH] if isinstance(text, str) else None,
    }
    return {key: value for key, value in entry.items() if value is not None}


def build_state_graph(graph: WorkflowGraph):
    """Compile a workflow description into a LangGraph StateGraph.

    Every node becomes a graph node standing for a Specialized Agent invocation, and
    every edge becomes a transition to another node or to the terminal sentinel.
    """
    state_graph = StateGraph(WorkflowState)

    for node_name in graph.nodes:
        # The node is a placeholder for the agent invocation the Orchestrator performs;
        # execution itself runs through execute_node, not through LangGraph.
        state_graph.add_node(node_name, _passthrough)

    state_graph.set_entry_point(graph.entry_point)

    for source, target in graph.edges.items():
        state_graph.add_edge(source, LANGGRAPH_END if target == END else target)

    for source, (router, branches) in graph.conditional_edges.items():
        mapping = {
            branch: (LANGGRAPH_END if target == END else target)
            for branch, target in branches.items()
        }
        state_graph.add_conditional_edges(source, _wrap_router(router), mapping)

    return state_graph.compile()


def _passthrough(state: WorkflowState) -> WorkflowState:
    return state


def _wrap_router(router):
    """Adapt a router that reads an agent output to LangGraph's state signature."""

    def _route(state: WorkflowState) -> str:
        outputs = state.get("agent_outputs", {}) if isinstance(state, dict) else {}
        current = state.get("current_node") if isinstance(state, dict) else None
        return router(outputs.get(current, {}) if current else {})

    return _route


def make_definition(
    workflow_type: str,
    version: str,
    graph: WorkflowGraph,
    output_schema: dict,
) -> WorkflowDefinition:
    """Validate a workflow description and wrap it as a registered definition."""
    graph.validate()
    return WorkflowDefinition(
        workflow_type=workflow_type,
        version=version,
        graph=graph,
        required_agent_roles=[role.value for role in graph.required_roles()],
        output_schema=output_schema,
    )
