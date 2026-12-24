"""Vendor onboarding workflow (Phase 7, Requirement 9.2).

    compliance_check -> document_verification -> (compliant)     -> approval_routing -> END
            ^                                    (non_compliant) -> compliance_check

Produces an onboarding checklist carrying compliance status, verified documents and the
approval chain.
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

WORKFLOW_TYPE = "vendor_onboarding"
VERSION = "1.0.0"

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "Onboarding checklist",
    "properties": {
        "workflow_type": {"type": "string"},
        "compliance_status": {"type": "string"},
        "verified_documents": {"type": "array"},
        "approval_chain": {"type": "array"},
        # The step that searched Team 1a's knowledge base: optional.
        **SEARCH_SCHEMA_PROPERTIES,
    },
    "required": [
        "workflow_type",
        "compliance_status",
        "verified_documents",
        "approval_chain",
    ],
}


def route_after_verification(agent_output: dict[str, Any]) -> str:
    """Send a compliant vendor to approval routing, otherwise back to compliance."""
    return "compliant" if agent_output.get("compliant") else "non_compliant"


def build_graph() -> WorkflowGraph:
    return WorkflowGraph(
        entry_point="compliance_check",
        nodes={
            "compliance_check": AgentRole.COMPLIANCE,
            "document_verification": AgentRole.DOCUMENT_VERIFICATION,
            "approval_routing": AgentRole.APPROVAL_ROUTING,
        },
        edges={
            "compliance_check": "document_verification",
            "approval_routing": END,
        },
        conditional_edges={
            "document_verification": (
                route_after_verification,
                {
                    "compliant": "approval_routing",
                    "non_compliant": "compliance_check",
                },
            )
        },
    )


def build_output_document(agent_outputs: dict[str, Any]) -> dict[str, Any]:
    """Assemble the onboarding checklist from what each agent produced."""
    compliance = agent_outputs.get("compliance_check", {})
    verification = agent_outputs.get("document_verification", {})
    approval = agent_outputs.get("approval_routing", {})
    return {
        "workflow_type": WORKFLOW_TYPE,
        "compliance_status": compliance.get("compliance_status", ""),
        "verified_documents": verification.get("verified_documents", []),
        "approval_chain": approval.get("approval_chain", []),
        **search_evidence(compliance),
    }


def build_workflow():
    return make_definition(WORKFLOW_TYPE, VERSION, build_graph(), OUTPUT_SCHEMA)


def build_compiled_graph():
    """The LangGraph StateGraph for this workflow (Requirement 2.1)."""
    return build_state_graph(build_graph())
