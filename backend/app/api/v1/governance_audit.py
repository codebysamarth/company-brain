from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.core.rbac import require_permissions, get_current_user
from backend.app.db.session import get_db
from backend.app.models.governance import AuditChecklist, AuditChecklistItem
from backend.app.models.auth import User
from backend.app.services.audit_service import (
    calculate_completion_percentage,
    can_complete_item,
    is_checklist_complete
)
from backend.app.schemas.governance import (
    AuditChecklistCreate,
    AuditChecklistResponse,
    AuditChecklistItemComplete,
    AuditChecklistItemResponse
)

router = APIRouter(prefix="/governance/audit-checklists", tags=["Governance - Audit Checklists"])

@router.get(
    "",
    response_model=List[AuditChecklistResponse],
    dependencies=[Depends(require_permissions("governance:view"))]
)
def list_audit_checklists(
    workflow_instance_id: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db)
):
    """List all audit checklists with optional workflow or status filtering."""
    query = db.query(AuditChecklist)
    if workflow_instance_id:
        query = query.filter(AuditChecklist.workflow_instance_id == workflow_instance_id)
    if status_filter:
        query = query.filter(AuditChecklist.status == status_filter)
    return query.all()

@router.get(
    "/{checklist_id}",
    response_model=AuditChecklistResponse,
    dependencies=[Depends(require_permissions("governance:view"))]
)
def get_audit_checklist(checklist_id: str, db: Session = Depends(get_db)):
    """Retrieve an audit checklist with all ordered items and completion details."""
    checklist = db.query(AuditChecklist).filter(AuditChecklist.id == checklist_id).first()
    if not checklist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit checklist not found")
    return checklist

@router.post(
    "",
    response_model=AuditChecklistResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permissions("governance:edit"))]
)
def create_audit_checklist(
    checklist_in: AuditChecklistCreate,
    db: Session = Depends(get_db)
):
    """Create a new audit checklist template with configurable items and dependencies."""
    new_checklist = AuditChecklist(
        template_name=checklist_in.template_name,
        workflow_instance_id=checklist_in.workflow_instance_id,
        status="in_progress",
        completion_percentage=0
    )
    db.add(new_checklist)
    db.flush()

    for item_data in checklist_in.items:
        new_item = AuditChecklistItem(
            checklist_id=new_checklist.id,
            item_order=item_data.order,
            description=item_data.description,
            required_evidence_type=item_data.required_evidence_type,
            assignee=item_data.assignee,
            is_sequential=item_data.is_sequential,
            completion_status="pending"
        )
        db.add(new_item)

    db.commit()
    db.refresh(new_checklist)
    return new_checklist

@router.post(
    "/{checklist_id}/items/{item_id}/complete",
    response_model=AuditChecklistResponse,
    dependencies=[Depends(require_permissions("governance:edit"))]
)
def complete_audit_item(
    checklist_id: str,
    item_id: str,
    complete_in: AuditChecklistItemComplete,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Mark an audit checklist item as complete with evidence attachment and timestamp.
    Enforces sequential dependencies if marked as sequential.
    Transitions checklist status to 'completed' when all items finish.
    """
    checklist = db.query(AuditChecklist).filter(AuditChecklist.id == checklist_id).first()
    if not checklist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checklist not found")
    
    item = db.query(AuditChecklistItem).filter(
        AuditChecklistItem.id == item_id,
        AuditChecklistItem.checklist_id == checklist_id
    ).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checklist item not found")
    
    if item.completion_status == "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Item is already completed")
    
    # Enforce sequential order
    if not can_complete_item(item, checklist.items):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sequential dependency violation: All preceding sequential items must be completed first"
        )
    
    now = datetime.now(timezone.utc)
    item.completion_status = "completed"
    item.completed_by = current_user.id
    item.completed_at = now
    item.evidence_attachment = None if complete_in.evidence_absent else complete_in.evidence_attachment

    # Update checklist completion percentage
    checklist.completion_percentage = calculate_completion_percentage(checklist.items)
    
    if is_checklist_complete(checklist.items):
        checklist.status = "completed"
        checklist.completed_at = now

    db.commit()
    db.refresh(checklist)
    return checklist
