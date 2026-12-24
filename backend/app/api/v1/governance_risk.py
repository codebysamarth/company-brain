from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session

from backend.app.core.rbac import require_permissions
from backend.app.db.session import get_db
from backend.app.models.governance import RiskRegister
from backend.app.models.auth import User
from backend.app.services.risk_service import calculate_risk_score, get_risk_level
from backend.app.schemas.governance import (
    RiskRegisterCreate,
    RiskRegisterUpdate,
    RiskRegisterResponse,
    RiskMatrixResponse,
    RiskMatrixCell
)

router = APIRouter(prefix="/governance/risks", tags=["Governance - Risk Register"])

def to_risk_response(entry: RiskRegister) -> RiskRegisterResponse:
    return RiskRegisterResponse(
        id=entry.id,
        title=entry.title,
        description=entry.description,
        likelihood=entry.likelihood,
        impact=entry.impact,
        score=entry.score,
        risk_level=get_risk_level(entry.score),
        mitigation_strategy=entry.mitigation_strategy,
        risk_owner=entry.risk_owner,
        status=entry.status,
        associated_workflow_type=entry.associated_workflow_type,
        created_at=entry.created_at,
        updated_at=entry.updated_at
    )

@router.get(
    "",
    response_model=List[RiskRegisterResponse],
    dependencies=[Depends(require_permissions("governance:view"))]
)
def list_risks(
    status_filter: Optional[str] = Query(None, alias="status"),
    workflow_type: Optional[str] = Query(None, alias="workflow_type"),
    sort_by: Optional[str] = Query("score", description="Sort by 'score', 'title', 'status', 'risk_owner', or 'created_at'"),
    order: Optional[str] = Query("desc", description="'asc' or 'desc'"),
    db: Session = Depends(get_db)
):
    """List risk register entries with optional status/workflow filtering and sorting."""
    query = db.query(RiskRegister)
    if status_filter:
        query = query.filter(RiskRegister.status == status_filter)
    if workflow_type:
        query = query.filter(RiskRegister.associated_workflow_type == workflow_type)
    
    sort_column_map = {
        "score": RiskRegister.score,
        "title": RiskRegister.title,
        "status": RiskRegister.status,
        "owner": RiskRegister.risk_owner,
        "risk_owner": RiskRegister.risk_owner,
        "created_at": RiskRegister.created_at,
    }
    sort_col = sort_column_map.get(sort_by or "score", RiskRegister.created_at)
    query = query.order_by(sort_col.desc() if order == "desc" else sort_col.asc())
    
    entries = query.all()
    return [to_risk_response(r) for r in entries]

@router.get(
    "/matrix",
    response_model=RiskMatrixResponse,
    dependencies=[Depends(require_permissions("governance:view"))]
)
def get_risk_matrix(db: Session = Depends(get_db)):
    """Generate 5x5 risk matrix grid populated with categorized risk entries."""
    entries = db.query(RiskRegister).all()
    cells: List[RiskMatrixCell] = []
    
    for l in range(1, 6):
        for i in range(1, 6):
            score = l * i
            matching = [to_risk_response(r) for r in entries if r.likelihood == l and r.impact == i]
            cells.append(
                RiskMatrixCell(
                    likelihood=l,
                    impact=i,
                    score=score,
                    risk_level=get_risk_level(score),
                    risks=matching
                )
            )
    return RiskMatrixResponse(grid=cells)

@router.get(
    "/{risk_id}",
    response_model=RiskRegisterResponse,
    dependencies=[Depends(require_permissions("governance:view"))]
)
def get_risk(risk_id: str, db: Session = Depends(get_db)):
    """Fetch single risk register entry by ID."""
    entry = db.query(RiskRegister).filter(RiskRegister.id == risk_id).first()
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Risk entry not found")
    return to_risk_response(entry)

@router.post(
    "",
    response_model=RiskRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permissions("governance:edit"))]
)
def create_risk(
    risk_in: RiskRegisterCreate,
    db: Session = Depends(get_db)
):
    """Create a new risk register entry with calculated risk score."""
    score = calculate_risk_score(risk_in.likelihood, risk_in.impact)
    new_entry = RiskRegister(
        title=risk_in.title,
        description=risk_in.description,
        likelihood=risk_in.likelihood,
        impact=risk_in.impact,
        score=score,
        mitigation_strategy=risk_in.mitigation_strategy,
        risk_owner=risk_in.risk_owner,
        status=risk_in.status,
        associated_workflow_type=risk_in.associated_workflow_type
    )
    db.add(new_entry)
    db.commit()
    db.refresh(new_entry)
    return to_risk_response(new_entry)

@router.put(
    "/{risk_id}",
    response_model=RiskRegisterResponse,
    dependencies=[Depends(require_permissions("governance:edit"))]
)
def update_risk(
    risk_id: str,
    risk_update: RiskRegisterUpdate,
    db: Session = Depends(get_db)
):
    """Update an existing risk register entry and recalculate score if likelihood/impact modified."""
    entry = db.query(RiskRegister).filter(RiskRegister.id == risk_id).first()
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Risk entry not found")
    
    update_data = risk_update.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(entry, field, val)
    
    # Recalculate score
    entry.score = calculate_risk_score(entry.likelihood, entry.impact)
    db.commit()
    db.refresh(entry)
    return to_risk_response(entry)

@router.delete(
    "/{risk_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_permissions("governance:edit"))]
)
def delete_risk(risk_id: str, db: Session = Depends(get_db)):
    """Delete a risk register entry."""
    entry = db.query(RiskRegister).filter(RiskRegister.id == risk_id).first()
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Risk entry not found")
    db.delete(entry)
    db.commit()
