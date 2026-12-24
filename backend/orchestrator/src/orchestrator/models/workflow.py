"""Workflow domain models (Phase 2).

Two layers live here, deliberately kept separate:

* ``WorkflowState`` is a ``TypedDict`` because it is the LangGraph state channel -
  LangGraph reads and writes it directly as a plain mapping.
* The ``*Request``/``*Response`` classes are Pydantic v2 models used by the
  Execution API (Phase 9) for validation and serialisation.

``workflow_state_to_response()`` maps between them so field definitions are not
duplicated across the two layers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, TypedDict

from pydantic import BaseModel, Field


class WorkflowType(str, Enum):
    """The four business workflows the Orchestrator supports (Requirement 9)."""

    PROCUREMENT_JUSTIFICATION = "procurement_justification"
    VENDOR_ONBOARDING = "vendor_onboarding"
    INVOICE_VERIFICATION = "invoice_verification"
    PROMPT_REGRESSION_TEST = "prompt_regression_test"


class WorkflowStatus(str, Enum):
    """Lifecycle status of a workflow instance.

    Mirrors the ``Literal["running", "completed", "failed", "cancelled"]`` in the
    design document's WorkflowState.
    """

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowState(TypedDict):
    """The LangGraph state channel for a workflow instance.

    Field-for-field as specified in the design document. Note: the document writes
    ``agent_outputs: dict[str, any]`` using the builtin ``any`` function; the correct
    annotation is ``typing.Any``, used here.
    """

    workflow_id: str
    workflow_type: str
    workflow_version: str
    current_node: str
    status: str
    context: dict
    agent_outputs: dict[str, Any]
    step_count: int
    created_at: str
    updated_at: str


@dataclass
class WorkflowDefinition:
    """A registered workflow: its compiled graph plus the metadata needed to validate
    and version it.

    ``graph`` holds a compiled LangGraph ``StateGraph``. It is typed ``Any`` so this
    module stays import-light and free of circular imports; Phase 7 builds the real
    graphs in ``orchestrator.workflows``.
    """

    workflow_type: str
    version: str
    graph: Any
    required_agent_roles: list[str] = field(default_factory=list)
    output_schema: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Execution API models (Phase 9)
# --------------------------------------------------------------------------- #
class CreateWorkflowRequest(BaseModel):
    """Body of ``POST /workflows``."""

    workflow_type: WorkflowType
    input_parameters: dict = Field(default_factory=dict)


class WorkflowResponse(BaseModel):
    """Summary of a workflow instance, returned by create and list endpoints."""

    workflow_id: str
    status: WorkflowStatus
    workflow_type: WorkflowType
    created_at: datetime


class WorkflowStateResponse(BaseModel):
    """Full current state of a workflow instance, returned by ``GET /workflows/{id}``."""

    workflow_id: str
    workflow_type: WorkflowType
    workflow_version: str
    current_node: str | None = None
    status: WorkflowStatus
    step_count: int = 0
    agent_outputs: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class WorkflowListFilter(BaseModel):
    """Query filters for ``GET /workflows`` (Requirement 7.6)."""

    status: WorkflowStatus | None = None
    workflow_type: WorkflowType | None = None
    created_after: datetime | None = None
    created_before: datetime | None = None


def workflow_state_to_response(state: WorkflowState) -> WorkflowStateResponse:
    """Map the LangGraph state channel onto the API response model."""
    return WorkflowStateResponse(
        workflow_id=state["workflow_id"],
        workflow_type=WorkflowType(state["workflow_type"]),
        workflow_version=state["workflow_version"],
        current_node=state.get("current_node") or None,
        status=WorkflowStatus(state["status"]),
        step_count=state.get("step_count", 0),
        agent_outputs=state.get("agent_outputs", {}),
        created_at=datetime.fromisoformat(state["created_at"]),
        updated_at=datetime.fromisoformat(state["updated_at"]),
    )
