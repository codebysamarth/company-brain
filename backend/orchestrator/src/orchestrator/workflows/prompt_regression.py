"""Prompt regression testing workflow (Phase 7, Requirement 9.4).

    test_generation -> test_execution -> comparison -> END

Produces a regression report carrying the test cases, their execution results and the
comparison analysis.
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

WORKFLOW_TYPE = "prompt_regression_test"
VERSION = "1.0.0"

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "Regression report",
    "properties": {
        "workflow_type": {"type": "string"},
        "test_cases": {"type": "array"},
        "execution_results": {"type": "array"},
        "comparison_analysis": {"type": "object"},
        # The step that searched Team 1a's knowledge base: optional.
        **SEARCH_SCHEMA_PROPERTIES,
    },
    "required": [
        "workflow_type",
        "test_cases",
        "execution_results",
        "comparison_analysis",
    ],
}


def build_graph() -> WorkflowGraph:
    """A linear workflow: every step has exactly one successor."""
    return WorkflowGraph(
        entry_point="test_generation",
        nodes={
            "test_generation": AgentRole.TEST_GENERATION,
            "test_execution": AgentRole.TEST_EXECUTION,
            "comparison": AgentRole.COMPARISON,
        },
        edges={
            "test_generation": "test_execution",
            "test_execution": "comparison",
            "comparison": END,
        },
    )


def build_output_document(agent_outputs: dict[str, Any]) -> dict[str, Any]:
    """Assemble the regression report from what each agent produced."""
    generation = agent_outputs.get("test_generation", {})
    execution = agent_outputs.get("test_execution", {})
    comparison = agent_outputs.get("comparison", {})
    return {
        "workflow_type": WORKFLOW_TYPE,
        "test_cases": generation.get("test_cases", []),
        "execution_results": execution.get("execution_results", []),
        "comparison_analysis": comparison.get("comparison_analysis", {}),
        **search_evidence(generation),
    }


def build_workflow():
    return make_definition(WORKFLOW_TYPE, VERSION, build_graph(), OUTPUT_SCHEMA)


def build_compiled_graph():
    """The LangGraph StateGraph for this workflow (Requirement 2.1)."""
    return build_state_graph(build_graph())
