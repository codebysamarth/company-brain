"""Execution API (Phase 9, Requirement 7).

The REST interface the frontend uses to start and manage workflows. Every route depends
on ``verify_authentication``. The Orchestrator is read from ``app.state.orchestrator``,
which the application assembly (Phase 12) provides.

Endpoints, as in the design document:

* ``POST /workflows`` - create and start a workflow; answers with its id and initial
  status once the initial state is stored, while the workflow runs in the background
  (Requirement 7.3: within 2 seconds).
* ``GET /workflows/{id}`` - the workflow's current state.
* ``POST /workflows/{id}/cancel`` - cancel a running workflow.
* ``GET /workflows`` - list workflows, filtered by status, type and creation date.

Agreed with the company beyond Requirement 7, for workflows that stopped (failed):

* ``POST /workflows/{id}/resume`` - continue from the step where it stopped.
* ``POST /workflows/{id}/restart`` - start over as a new instance with the same inputs.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from typing import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from orchestrator.api.auth import verify_authentication
from orchestrator.core.orchestrator import (
    Orchestrator,
    WorkflowNotFoundError,
    WorkflowStateError,
    WorkflowValidationError,
)
from orchestrator.models.workflow import (
    CreateWorkflowRequest,
    WorkflowListFilter,
    WorkflowResponse,
    WorkflowState,
    WorkflowStateResponse,
    workflow_state_to_response,
)

router = APIRouter(dependencies=[Depends(verify_authentication)])


def get_orchestrator(request: Request) -> Orchestrator:
    return request.app.state.orchestrator


def _summary(state: WorkflowState) -> WorkflowResponse:
    return WorkflowResponse(
        workflow_id=state["workflow_id"],
        status=state["status"],
        workflow_type=state["workflow_type"],
        created_at=datetime.fromisoformat(state["created_at"]),
    )


def _not_found(workflow_id: str) -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND, f"No workflow instance '{workflow_id}'"
    )


@contextmanager
def _lifecycle_errors(workflow_id: str) -> Iterator[None]:
    """Map lifecycle failures onto HTTP: unknown id -> 404, wrong status -> 409."""
    try:
        UUID(workflow_id)
    except ValueError:
        raise _not_found(workflow_id) from None
    try:
        yield
    except WorkflowNotFoundError:
        raise _not_found(workflow_id) from None
    except WorkflowStateError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


async def _load(orchestrator: Orchestrator, workflow_id: str) -> WorkflowState:
    with _lifecycle_errors(workflow_id):
        state = await orchestrator.state_persister.load(workflow_id)
    if state is None:
        raise _not_found(workflow_id)
    return state


@router.post("/workflows", response_model=WorkflowResponse)
async def create_workflow(
    request: CreateWorkflowRequest,
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> WorkflowResponse:
    """Create and start a workflow instance (Requirements 7.1, 7.3)."""
    try:
        workflow_id = await orchestrator.instantiate_workflow(
            request.workflow_type.value, request.input_parameters
        )
    except WorkflowValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    # The initial state is stored before the run starts, so this is the initial status.
    state = await _load(orchestrator, workflow_id)
    orchestrator.start_workflow(workflow_id)
    return _summary(state)


@router.get("/workflows/{workflow_id}", response_model=WorkflowStateResponse)
async def get_workflow_state(
    workflow_id: str,
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> WorkflowStateResponse:
    """The most recently persisted state of a workflow (Requirement 7.2)."""
    return workflow_state_to_response(await _load(orchestrator, workflow_id))


@router.post("/workflows/{workflow_id}/cancel", response_model=WorkflowResponse)
async def cancel_workflow(
    workflow_id: str,
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> WorkflowResponse:
    """Cancel a running workflow (Requirement 7.4)."""
    with _lifecycle_errors(workflow_id):
        state = await orchestrator.cancel_workflow(workflow_id)
    return _summary(state)


@router.get("/workflows", response_model=list[WorkflowResponse])
async def list_workflows(
    filters: WorkflowListFilter = Depends(),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> list[WorkflowResponse]:
    """Workflows matching every given filter, newest first (Requirement 7.6)."""
    rows = await orchestrator.state_persister.list_workflows(filters, limit, offset)
    return [WorkflowResponse(**row) for row in rows]


@router.post("/workflows/{workflow_id}/resume", response_model=WorkflowResponse)
async def resume_workflow(
    workflow_id: str,
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> WorkflowResponse:
    """Continue a failed workflow from the step where it stopped (agreed addition)."""
    with _lifecycle_errors(workflow_id):
        state = await orchestrator.resume_workflow(workflow_id)
    return _summary(state)


@router.post("/workflows/{workflow_id}/restart", response_model=WorkflowResponse)
async def restart_workflow(
    workflow_id: str,
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> WorkflowResponse:
    """Start a failed workflow over as a new instance (agreed addition)."""
    with _lifecycle_errors(workflow_id):
        new_id = await orchestrator.restart_workflow(workflow_id)
    return _summary(await _load(orchestrator, new_id))
