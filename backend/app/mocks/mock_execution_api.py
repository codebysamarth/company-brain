from typing import Dict, List, Optional, Any
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.rbac import enforce_workflow_trigger_permissions, require_permissions
from backend.app.db.session import get_db
from backend.app.models.auth import User
from backend.app.mocks.simulation_engine import (
    simulation_engine,
    WorkflowInstance,
    AgentEvent
)

router = APIRouter(prefix="/mock/workflows", tags=["Mock Team 1b Execution API"])

class CreateWorkflowRequest(BaseModel):
    workflow_type: str
    input_parameters: Dict[str, Any] = {}
    auto_simulate: bool = True
    simulation_speed: float = 0.1  # seconds between agent events

class FailWorkflowRequest(BaseModel):
    reason: str = "Simulated tool execution error"

@router.post("", response_model=WorkflowInstance, status_code=status.HTTP_201_CREATED)
async def create_mock_workflow(
    req: CreateWorkflowRequest,
    current_user: User = Depends(require_permissions("workflows:trigger")),
    db: Session = Depends(get_db),
):
    """
    Simulate Team 1b Execution API: POST /workflows.
    Creates a new workflow instance and starts simulated multi-agent execution loop.
    """
    enforce_workflow_trigger_permissions(req.workflow_type, current_user, db)
    instance = simulation_engine.get_or_create_workflow(
        workflow_type=req.workflow_type,
        input_params=req.input_parameters
    )

    if req.auto_simulate:
        simulation_engine.start_background_simulation(
            workflow_id=instance.id,
            delay_between_steps=req.simulation_speed
        )

    return instance

@router.get("", response_model=List[WorkflowInstance])
async def list_mock_workflows(
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """
    Simulate Team 1b Execution API: GET /workflows.
    Lists all mock workflow instances.
    """
    return list(simulation_engine.workflows.values())

@router.get("/{workflow_id}", response_model=WorkflowInstance)
async def get_mock_workflow(
    workflow_id: str,
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """
    Simulate Team 1b Execution API: GET /workflows/{id}.
    Retrieves the current state, status, and output of a workflow instance.
    """
    if workflow_id not in simulation_engine.workflows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow instance '{workflow_id}' not found"
        )
    return simulation_engine.workflows[workflow_id]

@router.post("/{workflow_id}/cancel", response_model=WorkflowInstance)
async def cancel_mock_workflow(
    workflow_id: str,
    current_user: User = Depends(require_permissions("workflows:cancel")),
):
    """
    Simulate Team 1b Execution API: POST /workflows/{id}/cancel.
    Cancels an active running workflow and halts background agent execution.
    """
    if workflow_id not in simulation_engine.workflows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow instance '{workflow_id}' not found"
        )
    instance = await simulation_engine.cancel_workflow(workflow_id)
    return instance

@router.get("/{workflow_id}/events", response_model=List[AgentEvent])
async def get_workflow_events(
    workflow_id: str,
    last_event_id: Optional[str] = None,
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """
    Retrieve historical agent reasoning events for a workflow.
    Supports delta fetching via last_event_id.
    """
    if workflow_id not in simulation_engine.workflows and workflow_id not in simulation_engine.events:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No events found for workflow '{workflow_id}'"
        )
    return simulation_engine.get_events_since(workflow_id, last_event_id)

@router.post("/{workflow_id}/fail", response_model=WorkflowInstance)
async def fail_mock_workflow(
    workflow_id: str,
    req: FailWorkflowRequest,
    current_user: User = Depends(require_permissions("workflows:cancel")),
):
    """
    Testing utility: Manually trigger workflow failure to test frontend error boundaries.
    """
    if workflow_id not in simulation_engine.workflows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow instance '{workflow_id}' not found"
        )
    instance = await simulation_engine.fail_workflow(workflow_id, req.reason)
    return instance
