"""Phase 2 verification: domain models match the specification exactly.

The enums fix the vocabulary the whole system depends on, so these tests assert the
exact member sets rather than spot-checking a few values. No database required.
"""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from orchestrator.models import (
    AgentExecutionStatus,
    AgentLoopStep,
    AgentOutput,
    AgentRole,
    CreateWorkflowRequest,
    IterationLog,
    MonitoringEvent,
    MonitoringEventType,
    TaskPayload,
    ToolCategory,
    ToolDefinition,
    ToolError,
    WorkflowState,
    WorkflowStatus,
    WorkflowType,
    workflow_state_to_response,
)


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
def test_agent_role_covers_every_role_the_requirements_name() -> None:
    """The thirteen roles the document enumerates, plus three it requires elsewhere.

    Requirements 9.2 and 9.3 name document verification, approval routing and
    cross-referencing agents, but the document's own enum omits all three. Without
    them the vendor onboarding and invoice verification workflows could not give each
    step its own agent.
    """
    documented = {
        "procurement_justification",
        "vendor_onboarding",
        "invoice_verification",
        "prompt_regression_test",
        "research",
        "analysis",
        "document_generation",
        "compliance",
        "data_extraction",
        "anomaly_detection",
        "test_generation",
        "test_execution",
        "comparison",
    }
    required_by_workflows = {
        "document_verification",
        "approval_routing",
        "cross_referencing",
    }

    assert {r.value for r in AgentRole} == documented | required_by_workflows


def test_agent_loop_steps_are_in_the_fixed_spec_order() -> None:
    """Requirement 5.3 / Property 16: the sequence is part of the contract."""
    assert [s.value for s in AgentLoopStep] == [
        "receive_input",
        "reason",
        "select_action",
        "execute_tool",
        "evaluate_result",
        "decide",
    ]


def test_workflow_types_are_the_four_business_workflows() -> None:
    assert {w.value for w in WorkflowType} == {
        "procurement_justification",
        "vendor_onboarding",
        "invoice_verification",
        "prompt_regression_test",
    }


def test_workflow_statuses_match_spec_literal() -> None:
    assert {s.value for s in WorkflowStatus} == {
        "running",
        "completed",
        "failed",
        "cancelled",
    }


def test_monitoring_event_types_cover_all_eight_spec_events() -> None:
    assert {e.value for e in MonitoringEventType} == {
        "agent_started",
        "agent_completed",
        "tool_invoked",
        "tool_result_received",
        "state_transitioned",
        "workflow_completed",
        "workflow_failed",
        "bottleneck_detected",
    }


def test_tool_categories_match_spec() -> None:
    assert {c.value for c in ToolCategory} == {
        "search",
        "database",
        "document_generation",
        "external_api",
    }


def test_agent_execution_statuses_cover_loop_terminations() -> None:
    assert {s.value for s in AgentExecutionStatus} == {
        "completed",
        "timeout",
        "cycle_detected",
        "failed",
    }


# --------------------------------------------------------------------------- #
# Tool models
# --------------------------------------------------------------------------- #
def test_tool_error_has_exactly_three_fields() -> None:
    """Property 11 requires exactly error_type, message and retryable."""
    assert set(ToolError.model_fields) == {"error_type", "message", "retryable"}


def test_tool_definition_carries_all_required_fields() -> None:
    """Property 9: a registered tool exposes name, schemas and description."""
    tool = ToolDefinition(
        name="search_api",
        description="Query Team 1a's unified search API",
        category=ToolCategory.SEARCH,
        input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"results": {"type": "array"}}},
    )
    assert tool.name and tool.description
    assert tool.input_schema and tool.output_schema
    assert tool.retryable is True  # spec default


def test_tool_definition_rejects_unknown_category() -> None:
    with pytest.raises(ValidationError):
        ToolDefinition(
            name="x", description="y", category="not_a_category",
            input_schema={}, output_schema={},
        )


# --------------------------------------------------------------------------- #
# Agent models
# --------------------------------------------------------------------------- #
def test_task_payload_carries_context_for_property_3() -> None:
    payload = TaskPayload(
        workflow_id="wf-1",
        step_id="research",
        task_type="procurement_justification",
        agent_role=AgentRole.RESEARCH,
        input_data={"title": "GPU cluster"},
        context={"prior": {"found": True}},
    )
    assert payload.context == {"prior": {"found": True}}
    assert payload.agent_role is AgentRole.RESEARCH


def test_agent_output_defaults_to_completed_non_terminating() -> None:
    out = AgentOutput()
    assert out.status is AgentExecutionStatus.COMPLETED
    assert out.iterations == 0
    assert out.should_terminate is False


def test_iteration_log_requires_all_four_content_fields() -> None:
    """Property 18: input, reasoning_trace, selected_action and output are mandatory."""
    log = IterationLog(
        iteration=0,
        input={"q": 1},
        reasoning_trace="considered the request",
        selected_action="search_api",
        output={"r": 2},
    )
    assert set(IterationLog.model_fields) >= {
        "input", "reasoning_trace", "selected_action", "output",
    }
    assert log.reasoning_trace and log.selected_action

    with pytest.raises(ValidationError):
        IterationLog(iteration=1, input={}, output={})  # missing the two text fields


# --------------------------------------------------------------------------- #
# Workflow models
# --------------------------------------------------------------------------- #
def test_workflow_state_declares_every_spec_key() -> None:
    assert set(WorkflowState.__annotations__) == {
        "workflow_id",
        "workflow_type",
        "workflow_version",
        "current_node",
        "status",
        "context",
        "agent_outputs",
        "step_count",
        "created_at",
        "updated_at",
    }


def test_create_workflow_request_rejects_unknown_workflow_type() -> None:
    with pytest.raises(ValidationError):
        CreateWorkflowRequest(workflow_type="not_a_workflow", input_parameters={})


def test_create_workflow_request_accepts_a_business_workflow() -> None:
    req = CreateWorkflowRequest(
        workflow_type="procurement_justification",
        input_parameters={"amount_usd": 48000},
    )
    assert req.workflow_type is WorkflowType.PROCUREMENT_JUSTIFICATION
    assert req.input_parameters["amount_usd"] == 48000


def test_workflow_state_maps_onto_the_api_response() -> None:
    now = datetime(2026, 8, 30, 12, 0, tzinfo=timezone.utc)
    state: WorkflowState = {
        "workflow_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
        "workflow_type": "procurement_justification",
        "workflow_version": "1.0.0",
        "current_node": "analysis",
        "status": "running",
        "context": {},
        "agent_outputs": {"research": {"found": 3}},
        "step_count": 2,
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }

    response = workflow_state_to_response(state)

    assert response.workflow_id == state["workflow_id"]
    assert response.workflow_type is WorkflowType.PROCUREMENT_JUSTIFICATION
    assert response.status is WorkflowStatus.RUNNING
    assert response.current_node == "analysis"
    assert response.step_count == 2
    assert response.agent_outputs == {"research": {"found": 3}}
    assert response.created_at == now


# --------------------------------------------------------------------------- #
# Monitoring events
# --------------------------------------------------------------------------- #
def test_monitoring_event_autofills_id_and_timestamp() -> None:
    event = MonitoringEvent(
        event_type=MonitoringEventType.AGENT_STARTED, workflow_id="wf-1"
    )
    assert event.event_id  # replay cursor must always exist
    assert event.timestamp.tzinfo is not None


def test_monitoring_event_to_dict_is_json_safe() -> None:
    event = MonitoringEvent(
        event_type=MonitoringEventType.TOOL_INVOKED,
        workflow_id="wf-1",
        payload={"tool_name": "search_api"},
    )
    payload = event.to_dict()

    assert payload["event_type"] == "tool_invoked"
    assert isinstance(payload["timestamp"], str)
    assert payload["payload"] == {"tool_name": "search_api"}
    assert set(payload) == {
        "event_id", "event_type", "workflow_id", "timestamp", "payload",
    }


def test_unique_event_ids_across_events() -> None:
    ids = {
        MonitoringEvent(
            event_type=MonitoringEventType.AGENT_STARTED, workflow_id="wf-1"
        ).event_id
        for _ in range(50)
    }
    assert len(ids) == 50
