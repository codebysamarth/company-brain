"""Invoice verification workflow (Phase 7, Requirement 9.3).

    data_extraction -> cross_referencing -> anomaly_detection -> END

Produces a verification result carrying extracted data, cross-reference matches and
anomaly flags.
"""
from __future__ import annotations

from typing import Any

from orchestrator.core.graph import END, WorkflowGraph
from orchestrator.models.agent import AgentRole
from orchestrator.workflows.builder import (
    SEARCH_SCHEMA_PROPERTIES,
    build_state_graph,
    make_definition,
    search_evidence,
)

WORKFLOW_TYPE = "invoice_verification"
VERSION = "1.0.0"

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "Verification result",
    "properties": {
        "workflow_type": {"type": "string"},
        "extracted_data": {"type": "object"},
        "cross_reference_matches": {"type": "array"},
        "anomaly_flags": {"type": "array"},
        # The step that searched Team 1a's knowledge base: optional.
        **SEARCH_SCHEMA_PROPERTIES,
    },
    "required": [
        "workflow_type",
        "extracted_data",
        "cross_reference_matches",
        "anomaly_flags",
    ],
}


def build_graph() -> WorkflowGraph:
    """A linear workflow: every step has exactly one successor."""
    return WorkflowGraph(
        entry_point="data_extraction",
        nodes={
            "data_extraction": AgentRole.DATA_EXTRACTION,
            "cross_referencing": AgentRole.CROSS_REFERENCING,
            "anomaly_detection": AgentRole.ANOMALY_DETECTION,
        },
        edges={
            "data_extraction": "cross_referencing",
            "cross_referencing": "anomaly_detection",
            "anomaly_detection": END,
        },
    )


def build_output_document(agent_outputs: dict[str, Any]) -> dict[str, Any]:
    """Assemble the verification result from what each agent produced."""
    extraction = agent_outputs.get("data_extraction", {})
    cross_reference = agent_outputs.get("cross_referencing", {})
    anomalies = agent_outputs.get("anomaly_detection", {})
    return {
        "workflow_type": WORKFLOW_TYPE,
        "extracted_data": extraction.get("extracted_data", {}),
        "cross_reference_matches": cross_reference.get("cross_reference_matches", []),
        "anomaly_flags": anomalies.get("anomaly_flags", []),
        **search_evidence(cross_reference),
    }


def build_workflow():
    return make_definition(WORKFLOW_TYPE, VERSION, build_graph(), OUTPUT_SCHEMA)


def build_compiled_graph():
    """The LangGraph StateGraph for this workflow (Requirement 2.1)."""
    return build_state_graph(build_graph())
