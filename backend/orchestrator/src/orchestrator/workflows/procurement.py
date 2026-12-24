"""Procurement justification workflow (Phase 7, Requirement 9.1).

    research -> analysis -> (approved)            -> document_generation -> END
                      ^     (needs_more_research) -> research

Produces a justification report carrying cost analysis, vendor comparison and a
recommendation.
"""
from __future__ import annotations

import re
from typing import Any

from orchestrator.core.graph import END, WorkflowGraph
from orchestrator.models.agent import AgentRole
from orchestrator.workflows.builder import (
    SEARCH_SCHEMA_PROPERTIES,
    build_state_graph,
    make_definition,
    search_evidence,
)

WORKFLOW_TYPE = "procurement_justification"
VERSION = "1.0.0"

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "Justification report",
    "properties": {
        "workflow_type": {"type": "string"},
        "cost_analysis": {"type": "object"},
        "vendor_comparison": {"type": "array"},
        "recommendation": {"type": "string"},
        # The step that searched Team 1a's knowledge base: optional.
        **SEARCH_SCHEMA_PROPERTIES,
    },
    "required": ["workflow_type", "cost_analysis", "vendor_comparison", "recommendation"],
}


def route_after_analysis(agent_output: dict[str, Any]) -> str:
    """Send an approved analysis to document generation, otherwise back to research."""
    return "approved" if agent_output.get("approved") else "needs_more_research"


def build_graph() -> WorkflowGraph:
    return WorkflowGraph(
        entry_point="research",
        nodes={
            "research": AgentRole.RESEARCH,
            "analysis": AgentRole.ANALYSIS,
            "document_generation": AgentRole.DOCUMENT_GENERATION,
        },
        edges={"research": "analysis", "document_generation": END},
        conditional_edges={
            "analysis": (
                route_after_analysis,
                {"approved": "document_generation", "needs_more_research": "research"},
            )
        },
    )


_QUOTE_PATTERN = re.compile(
    r"(?:Vendor\s+[A-Z]\s*\(([^)]+)\)|([A-Z][A-Za-z0-9&.\- ]{1,40}?))\s+quoted\s+(?:USD|\$)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _extract_rag_quotes(evidence: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Extract live vendor quotes from top high-relevance Team 1a evidence when present."""
    if not evidence:
        return [], ""
    top = evidence[0]
    score = top.get("relevance_score", 0)
    if not isinstance(score, (int, float)) or score < 0.5:
        return [], ""
    text = str(top.get("excerpt") or top.get("chunk_text") or top.get("snippet") or top.get("text") or "")
    if not text:
        return [], ""

    quotes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _QUOTE_PATTERN.finditer(text):
        raw_vendor = (match.group(1) or match.group(2) or "").strip()
        if ":" in raw_vendor:
            raw_vendor = raw_vendor.split(":")[-1].strip()
        try:
            cost = int(float(match.group(3).replace(",", "")))
        except ValueError:
            continue
        if raw_vendor and cost > 0 and raw_vendor not in seen:
            seen.add(raw_vendor)
            quotes.append({"vendor": raw_vendor, "quoted_cost": cost})
    return quotes, str(top.get("title") or "Knowledge Base")


def build_output_document(agent_outputs: dict[str, Any]) -> dict[str, Any]:
    """Assemble the justification report from what each agent produced."""
    analysis = agent_outputs.get("analysis", {})
    research = agent_outputs.get("research", {})
    document = agent_outputs.get("document_generation", {})
    rag = search_evidence(research)
    rag_quotes, top_title = _extract_rag_quotes(rag.get("supporting_evidence", []))

    if len(rag_quotes) >= 2:
        sorted_quotes = sorted(rag_quotes, key=lambda q: q["quoted_cost"])
        lowest = sorted_quotes[0]
        highest = sorted_quotes[-1]
        cost_analysis = {
            "lowest_cost": lowest["quoted_cost"],
            "spread": highest["quoted_cost"] - lowest["quoted_cost"],
        }
        vendor_comparison = rag_quotes
        recommendation = (
            f"Proceed with {lowest['vendor']} on cost and evidence grounds "
            f"(lowest quote ${lowest['quoted_cost']:,} from \"{top_title}\")"
        )
    else:
        cost_analysis = analysis.get("cost_analysis", {})
        vendor_comparison = research.get("vendor_comparison", [])
        recommendation = document.get("recommendation", "")

    return {
        "workflow_type": WORKFLOW_TYPE,
        "cost_analysis": cost_analysis,
        "vendor_comparison": vendor_comparison,
        "recommendation": recommendation,
        **rag,
    }


def build_workflow():
    return make_definition(WORKFLOW_TYPE, VERSION, build_graph(), OUTPUT_SCHEMA)


def build_compiled_graph():
    """The LangGraph StateGraph for this workflow (Requirement 2.1)."""
    return build_state_graph(build_graph())
