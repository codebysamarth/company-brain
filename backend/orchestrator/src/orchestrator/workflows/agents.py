"""Deterministic agents for the business workflows (Phase 7).

Each agent produces the fields its workflow's output document needs, so a workflow can
be run end to end and its document checked against the schema without a model runtime.
Outputs depend only on the task payload, so the same input always produces the same run.

The first information-gathering step of each workflow also queries Team 1a's Search API
(Requirement 6) with a query built from the workflow's input parameters: it selects the
``search_api`` tool and terminates in the same iteration, so the agent loop runs the
search and returns its results as part of the step's output.
"""
from __future__ import annotations

import re
from typing import Any

from orchestrator.models.agent import AgentOutput, AgentRole, TaskPayload

SEARCH_TOOL_NAME = "search_api"
MAX_QUERY_LENGTH = 300
_FIELD = re.compile(r"\{(\w+)\}")


class WorkflowStubAgent:
    """An agent that returns a fixed result for its role and terminates."""

    max_iterations = 10

    def __init__(
        self,
        role: AgentRole,
        result: dict[str, Any],
        reasoning: str,
        available_tools: list[str] | None = None,
    ) -> None:
        self.role = role
        self.result = result
        self.reasoning = reasoning
        self.available_tools = available_tools or []
        self.call_count = 0

    async def execute(self, task_payload: TaskPayload) -> AgentOutput:
        self.call_count += 1
        return AgentOutput(
            result=dict(self.result),
            reasoning=self.reasoning,
            action="respond",
            should_terminate=True,
        )


def build_search_query(template: str, input_parameters: dict[str, Any]) -> str:
    """The query for a step: the caller's own ``query``, else the template filled in.

    ``{field}`` placeholders take the input parameter of that name when it is a string
    or a number; a missing field is dropped, so the template's own words remain.
    """
    explicit = input_parameters.get("query")
    if isinstance(explicit, str) and explicit.strip():
        return " ".join(explicit.split())[:MAX_QUERY_LENGTH]

    def field(match: re.Match) -> str:
        value = input_parameters.get(match.group(1))
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return ""
        return str(value)

    return " ".join(_FIELD.sub(field, template).split())[:MAX_QUERY_LENGTH]


class SearchingStubAgent(WorkflowStubAgent):
    """A workflow step that looks its subject up with the Search API, then terminates.

    The fixed result is returned as before, with the search request beside it; the loop
    runs the search and adds what came back as ``tool_result``.
    """

    def __init__(
        self, role: AgentRole, result: dict[str, Any], reasoning: str, query_template: str
    ) -> None:
        super().__init__(role, result, reasoning, available_tools=[SEARCH_TOOL_NAME])
        self.query_template = query_template

    async def execute(self, task_payload: TaskPayload) -> AgentOutput:
        self.call_count += 1
        params = task_payload.input_parameters
        tool_input: dict[str, Any] = {"query": build_search_query(self.query_template, params)}
        filters = params.get("search_filters")
        if isinstance(filters, dict) and filters:
            tool_input["filters"] = filters
        return AgentOutput(
            result={**self.result, "tool_input": tool_input},
            reasoning=self.reasoning,
            action=SEARCH_TOOL_NAME,
            should_terminate=True,
        )


# --------------------------------------------------------------------------- #
# Procurement justification
# --------------------------------------------------------------------------- #
def research_agent() -> WorkflowStubAgent:
    return SearchingStubAgent(
        AgentRole.RESEARCH,
        {
            "vendor_comparison": [
                {"vendor": "Vendor A", "quoted_cost": 48000},
                {"vendor": "Vendor B", "quoted_cost": 52500},
            ]
        },
        "Gathered quotes from the candidate vendors",
        "{item} vendor pricing and quotes",
    )


def analysis_agent(approved: bool = True) -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.ANALYSIS,
        {
            "approved": approved,
            "cost_analysis": {"lowest_cost": 48000, "spread": 4500},
        },
        "Compared quoted costs against the requested budget",
    )


def document_generation_agent() -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.DOCUMENT_GENERATION,
        {"recommendation": "Proceed with Vendor A on cost grounds"},
        "Drafted the justification from the analysis",
    )


# --------------------------------------------------------------------------- #
# Vendor onboarding
# --------------------------------------------------------------------------- #
def compliance_agent() -> WorkflowStubAgent:
    return SearchingStubAgent(
        AgentRole.COMPLIANCE,
        {"compliance_status": "passed"},
        "Checked the vendor against the compliance criteria",
        "vendor onboarding compliance requirements {vendor_name}",
    )


def document_verification_agent(compliant: bool = True) -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.DOCUMENT_VERIFICATION,
        {
            "compliant": compliant,
            "verified_documents": ["tax_certificate", "insurance_policy"],
        },
        "Verified the documents the vendor supplied",
    )


def approval_routing_agent() -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.APPROVAL_ROUTING,
        {"approval_chain": ["procurement_lead", "finance_director"]},
        "Routed the onboarding for approval",
    )


# --------------------------------------------------------------------------- #
# Invoice verification
# --------------------------------------------------------------------------- #
def data_extraction_agent() -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.DATA_EXTRACTION,
        {"extracted_data": {"invoice_number": "INV-2026-0042", "total": 48000}},
        "Extracted the invoice fields",
    )


def cross_referencing_agent() -> WorkflowStubAgent:
    return SearchingStubAgent(
        AgentRole.CROSS_REFERENCING,
        {"cross_reference_matches": [{"purchase_order": "PO-771", "matched": True}]},
        "Cross-referenced the invoice against purchase orders",
        "purchase order {po_number} {vendor} invoice",
    )


def anomaly_detection_agent() -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.ANOMALY_DETECTION,
        {"anomaly_flags": []},
        "Checked the invoice for anomalies",
    )


# --------------------------------------------------------------------------- #
# Prompt regression testing
# --------------------------------------------------------------------------- #
def test_generation_agent() -> WorkflowStubAgent:
    return SearchingStubAgent(
        AgentRole.TEST_GENERATION,
        {"test_cases": [{"id": "tc-1", "prompt": "summarise the contract"}]},
        "Generated the regression test cases",
        "{prompt_name} prompt evaluation test cases",
    )


def test_execution_agent() -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.TEST_EXECUTION,
        {"execution_results": [{"id": "tc-1", "status": "passed"}]},
        "Executed the generated test cases",
    )


def comparison_agent() -> WorkflowStubAgent:
    return WorkflowStubAgent(
        AgentRole.COMPARISON,
        {"comparison_analysis": {"regressions": 0, "improvements": 1}},
        "Compared results against the previous baseline",
    )


def default_agents(approved: bool = True, compliant: bool = True) -> dict:
    """Every workflow agent, keyed by role, ready to register.

    ``approved`` and ``compliant`` drive the two conditional branches, so both paths
    through the branching workflows can be exercised.
    """
    return {
        AgentRole.RESEARCH: research_agent(),
        AgentRole.ANALYSIS: analysis_agent(approved),
        AgentRole.DOCUMENT_GENERATION: document_generation_agent(),
        AgentRole.COMPLIANCE: compliance_agent(),
        AgentRole.DOCUMENT_VERIFICATION: document_verification_agent(compliant),
        AgentRole.APPROVAL_ROUTING: approval_routing_agent(),
        AgentRole.DATA_EXTRACTION: data_extraction_agent(),
        AgentRole.CROSS_REFERENCING: cross_referencing_agent(),
        AgentRole.ANOMALY_DETECTION: anomaly_detection_agent(),
        AgentRole.TEST_GENERATION: test_generation_agent(),
        AgentRole.TEST_EXECUTION: test_execution_agent(),
        AgentRole.COMPARISON: comparison_agent(),
    }
