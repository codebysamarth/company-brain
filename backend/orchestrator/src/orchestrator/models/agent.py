"""Agent domain models (Phase 2).

Covers the roles an agent can hold, the fixed steps of the deterministic agent loop,
and the payload/output/log records that flow through it (Requirement 5).

Specialized agents are deterministic stubs rather than live LLM calls, so
``reasoning_trace`` carries the stub's recorded rationale; nothing here assumes a
model runtime.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AgentRole(str, Enum):
    """Every registered specialized-agent role.

    The design document's thirteen roles, plus the three that Requirements 9.2 and 9.3
    name but that list omits. The first four name the business workflows; the rest
    are the per-step agents those workflows coordinate.
    """

    PROCUREMENT = "procurement_justification"
    VENDOR_ONBOARDING = "vendor_onboarding"
    INVOICE_VERIFICATION = "invoice_verification"
    PROMPT_REGRESSION = "prompt_regression_test"
    RESEARCH = "research"
    ANALYSIS = "analysis"
    DOCUMENT_GENERATION = "document_generation"
    COMPLIANCE = "compliance"
    # Requirements 9.2 and 9.3 name document verification, approval routing and
    # cross-referencing agents, though the document's own enum omits all three.
    DOCUMENT_VERIFICATION = "document_verification"
    APPROVAL_ROUTING = "approval_routing"
    DATA_EXTRACTION = "data_extraction"
    CROSS_REFERENCING = "cross_referencing"
    ANOMALY_DETECTION = "anomaly_detection"
    TEST_GENERATION = "test_generation"
    TEST_EXECUTION = "test_execution"
    COMPARISON = "comparison"


class AgentLoopStep(str, Enum):
    """The fixed sequence every agent-loop iteration follows (Requirement 5.3).

    Property 16 asserts no step is skipped or reordered, so declaration order here is
    the contract.
    """

    RECEIVE_INPUT = "receive_input"
    REASON = "reason"
    SELECT_ACTION = "select_action"
    EXECUTE_TOOL = "execute_tool"
    EVALUATE_RESULT = "evaluate_result"
    DECIDE = "decide"


class AgentExecutionStatus(str, Enum):
    """Terminal status of an agent-loop run.

    ``TIMEOUT`` covers both the 10-iteration cap (Requirement 5.1) and the 120-second
    task timeout (Requirement 1.5); ``CYCLE_DETECTED`` is Requirement 5.2.
    """

    COMPLETED = "completed"
    TIMEOUT = "timeout"
    CYCLE_DETECTED = "cycle_detected"
    FAILED = "failed"


class TaskPayload(BaseModel):
    """A unit of work routed from the Orchestrator to a specialized agent.

    ``context`` carries the Context Store entries for the workflow instance, included
    at routing time (Requirement 1.4 / Property 3). ``input_parameters`` are the ones
    the workflow was created with, so an agent can act on them (e.g. a search query).
    """

    workflow_id: str
    step_id: str
    task_type: str
    agent_role: AgentRole
    input_data: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    input_parameters: dict[str, Any] = Field(default_factory=dict)


class AgentOutput(BaseModel):
    """The result of an agent-loop run, or of a single iteration within one."""

    status: AgentExecutionStatus = AgentExecutionStatus.COMPLETED
    result: dict[str, Any] = Field(default_factory=dict)
    iterations: int = 0
    reasoning: str = ""
    action: str = ""
    should_terminate: bool = False
    # Execution metrics for the invocation (Requirement 10.4).
    token_usage: int = 0
    tool_call_count: int = 0


class IterationLog(BaseModel):
    """One agent-loop iteration, persisted to ``agent_loop_logs`` (Requirement 5.5).

    Property 18 requires all four content fields to be present and non-null.
    """

    iteration: int
    input: dict[str, Any] = Field(default_factory=dict)
    reasoning_trace: str
    selected_action: str
    output: dict[str, Any] = Field(default_factory=dict)
