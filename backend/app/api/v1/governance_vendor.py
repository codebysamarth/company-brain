from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session

from backend.app.core.rbac import require_permissions, get_current_user
from backend.app.db.session import get_db
from backend.app.models.governance import VendorEvaluation
from backend.app.models.auth import User
from backend.app.services.vendor_service import calculate_weighted_total, rank_vendors, validate_weights
from backend.app.schemas.governance import (
    VendorEvaluationCreate,
    VendorEvaluationResponse,
    VendorSessionSummary,
    VendorWeights,
    VendorScores
)

router = APIRouter(prefix="/governance/vendor-evaluations", tags=["Governance - Vendor Evaluation"])

@router.get(
    "",
    response_model=List[VendorEvaluationResponse],
    dependencies=[Depends(require_permissions("governance:view"))]
)
def list_vendor_evaluations(
    session_id: Optional[str] = None,
    completed: Optional[bool] = None,
    db: Session = Depends(get_db)
):
    """List vendor evaluations with optional session_id filter."""
    query = db.query(VendorEvaluation)
    if session_id:
        query = query.filter(VendorEvaluation.session_id == session_id)
    if completed is not None:
        query = query.filter(VendorEvaluation.completed == completed)
    return query.all()

@router.get(
    "/session/{session_id}/summary",
    response_model=VendorSessionSummary,
    dependencies=[Depends(require_permissions("governance:view"))]
)
def get_session_summary(
    session_id: str,
    db: Session = Depends(get_db)
):
    """
    Generate summary report with scores, descending rankings, and evaluator recommendations
    for all vendors evaluated in a given session.
    """
    evaluations = db.query(VendorEvaluation).filter(
        VendorEvaluation.session_id == session_id,
        VendorEvaluation.completed == True,  # noqa: E712
    ).all()
    
    if not evaluations:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No vendor evaluations found for this session ID"
        )
    
    rankings = rank_vendors(evaluations)
    return VendorSessionSummary(
        session_id=session_id,
        evaluations_count=len(evaluations),
        rankings=rankings
    )

@router.get(
    "/{eval_id}",
    response_model=VendorEvaluationResponse,
    dependencies=[Depends(require_permissions("governance:view"))]
)
def get_vendor_evaluation(eval_id: str, db: Session = Depends(get_db)):
    """Retrieve a single vendor evaluation by ID."""
    evaluation = db.query(VendorEvaluation).filter(VendorEvaluation.id == eval_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vendor evaluation not found")
    return evaluation

@router.post(
    "",
    response_model=VendorEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permissions("governance:edit"))]
)
def create_vendor_evaluation(
    eval_in: VendorEvaluationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new vendor evaluation with automatic weighted score computation."""
    weights = eval_in.weights or VendorWeights()
    if not validate_weights(weights):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vendor evaluation weights must sum to exactly 100"
        )
    
    weighted_total = calculate_weighted_total(eval_in.scores, weights)
    new_eval = VendorEvaluation(
        session_id=eval_in.session_id,
        vendor_name=eval_in.vendor_name,
        compliance_score=eval_in.scores.compliance,
        cost_score=eval_in.scores.cost_competitiveness,
        capability_score=eval_in.scores.technical_capability,
        reliability_score=eval_in.scores.reliability,
        weight_compliance=weights.compliance,
        weight_cost=weights.cost_competitiveness,
        weight_capability=weights.technical_capability,
        weight_reliability=weights.reliability,
        weighted_total=weighted_total,
        recommendation=eval_in.recommendation,
        evaluator_id=current_user.id,
        completed=eval_in.completed
    )
    db.add(new_eval)
    db.commit()
    db.refresh(new_eval)
    return new_eval
