"""LangGraph workflow definitions (Phase 7).

The four business workflows the system supports (Requirement 9), each described once as
a workflow graph and compiled from that description into a LangGraph StateGraph.
"""
from __future__ import annotations

from typing import Any, Callable

from orchestrator.models.workflow import WorkflowDefinition
from orchestrator.workflows import (
    invoice_verification,
    procurement,
    prompt_regression,
    vendor_onboarding,
)
from orchestrator.workflows.builder import build_state_graph, make_definition

# Every workflow module, keyed by the workflow type it defines.
WORKFLOW_MODULES = {
    procurement.WORKFLOW_TYPE: procurement,
    vendor_onboarding.WORKFLOW_TYPE: vendor_onboarding,
    invoice_verification.WORKFLOW_TYPE: invoice_verification,
    prompt_regression.WORKFLOW_TYPE: prompt_regression,
}


def all_workflow_definitions() -> list[WorkflowDefinition]:
    """Every business workflow, ready to register with the Orchestrator."""
    return [module.build_workflow() for module in WORKFLOW_MODULES.values()]


def output_schema_for(workflow_type: str) -> dict[str, Any]:
    """The output schema a workflow type's document must conform to."""
    return WORKFLOW_MODULES[workflow_type].OUTPUT_SCHEMA


def document_builder_for(workflow_type: str) -> Callable[[dict], dict] | None:
    """The builder that assembles a workflow's structured output document."""
    module = WORKFLOW_MODULES.get(workflow_type)
    return getattr(module, "build_output_document", None) if module else None


def build_output_document(workflow_type: str, agent_outputs: dict) -> dict[str, Any]:
    """Produce the structured document for a completed workflow (Requirement 9.5)."""
    builder = document_builder_for(workflow_type)
    if builder is None:
        raise KeyError(f"No output document builder for workflow '{workflow_type}'")
    return builder(agent_outputs)


__all__ = [
    "WORKFLOW_MODULES",
    "all_workflow_definitions",
    "build_output_document",
    "build_state_graph",
    "document_builder_for",
    "invoice_verification",
    "make_definition",
    "output_schema_for",
    "procurement",
    "prompt_regression",
    "vendor_onboarding",
]
