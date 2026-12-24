from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from typing import List, Optional, Literal, Dict
from datetime import datetime

# ==================== RISK REGISTER SCHEMAS ====================

class RiskRegisterCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    description: str = Field(..., min_length=1)
    likelihood: int = Field(..., ge=1, le=5)
    impact: int = Field(..., ge=1, le=5)
    mitigation_strategy: str = Field(..., min_length=1)
    risk_owner: str = Field(..., min_length=1, max_length=255)
    status: Literal["identified", "mitigating", "resolved", "accepted"] = "identified"
    associated_workflow_type: Optional[str] = None

class RiskRegisterUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=500)
    description: Optional[str] = Field(None, min_length=1)
    likelihood: Optional[int] = Field(None, ge=1, le=5)
    impact: Optional[int] = Field(None, ge=1, le=5)
    mitigation_strategy: Optional[str] = Field(None, min_length=1)
    risk_owner: Optional[str] = Field(None, min_length=1, max_length=255)
    status: Optional[Literal["identified", "mitigating", "resolved", "accepted"]] = None
    associated_workflow_type: Optional[str] = None

class RiskRegisterResponse(BaseModel):
    id: str
    title: str
    description: str
    likelihood: int
    impact: int
    score: int
    risk_level: Literal["low", "medium", "high", "critical"]
    mitigation_strategy: str
    risk_owner: str
    status: str
    associated_workflow_type: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class RiskMatrixCell(BaseModel):
    likelihood: int
    impact: int
    score: int
    risk_level: str
    risks: List[RiskRegisterResponse] = []

class RiskMatrixResponse(BaseModel):
    grid: List[RiskMatrixCell]

# ==================== VENDOR EVALUATION SCHEMAS ====================

class VendorScores(BaseModel):
    compliance: int = Field(..., ge=0, le=100)
    cost_competitiveness: int = Field(..., ge=0, le=100)
    technical_capability: int = Field(..., ge=0, le=100)
    reliability: int = Field(..., ge=0, le=100)

class VendorWeights(BaseModel):
    compliance: int = Field(default=25, ge=0, le=100)
    cost_competitiveness: int = Field(default=25, ge=0, le=100)
    technical_capability: int = Field(default=25, ge=0, le=100)
    reliability: int = Field(default=25, ge=0, le=100)

    @model_validator(mode="after")
    def validate_sum(self) -> "VendorWeights":
        total = (
            self.compliance
            + self.cost_competitiveness
            + self.technical_capability
            + self.reliability
        )
        if abs(total - 100) > 1e-6:
            raise ValueError("Vendor evaluation weights must sum to exactly 100")
        return self

class VendorEvaluationCreate(BaseModel):
    session_id: str
    vendor_name: str = Field(..., min_length=1, max_length=255)
    scores: VendorScores
    weights: Optional[VendorWeights] = Field(default_factory=VendorWeights)
    recommendation: Optional[str] = None
    completed: bool = False

class VendorEvaluationResponse(BaseModel):
    id: str
    session_id: str
    vendor_name: str
    compliance_score: int
    cost_score: int
    capability_score: int
    reliability_score: int
    weight_compliance: int
    weight_cost: int
    weight_capability: int
    weight_reliability: int
    weighted_total: float
    recommendation: Optional[str] = None
    evaluator_id: Optional[str] = None
    completed: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class VendorRankedItem(BaseModel):
    rank: int
    vendor_name: str
    evaluation_id: str
    weighted_total: float
    scores: VendorScores
    recommendation: Optional[str] = None

class VendorSessionSummary(BaseModel):
    session_id: str
    evaluations_count: int
    rankings: List[VendorRankedItem]

# ==================== AUDIT CHECKLIST SCHEMAS ====================

class AuditChecklistItemCreate(BaseModel):
    order: int = Field(..., ge=1)
    description: str = Field(..., min_length=1)
    required_evidence_type: str = Field(..., min_length=1)
    assignee: str = Field(..., min_length=1)
    is_sequential: bool = False

class AuditChecklistCreate(BaseModel):
    template_name: str = Field(..., min_length=1, max_length=255)
    workflow_instance_id: Optional[str] = None
    items: List[AuditChecklistItemCreate] = Field(..., min_length=1)

    @field_validator("template_name")
    @classmethod
    def validate_template_name(cls, v: str) -> str:
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("Template name cannot be empty")
        return trimmed

    @field_validator("workflow_instance_id")
    @classmethod
    def normalize_workflow_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        trimmed = v.strip()
        return trimmed or None

    @field_validator("items")
    @classmethod
    def validate_unique_orders(cls, items: List[AuditChecklistItemCreate]) -> List[AuditChecklistItemCreate]:
        orders = [item.order for item in items]
        if len(orders) != len(set(orders)):
            raise ValueError("Checklist item order numbers must be unique")
        return items

class AuditChecklistItemResponse(BaseModel):
    id: str
    checklist_id: str
    item_order: int
    description: str
    required_evidence_type: str
    assignee: str
    is_sequential: bool
    completion_status: Literal["pending", "completed"]
    completed_by: Optional[str] = None
    completed_at: Optional[datetime] = None
    evidence_attachment: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

_FABRICATED_EVIDENCE_PLACEHOLDERS = {
    "evidence-hash-auto-generated",
    "hash:verified-artifact-digest",
}

class AuditChecklistItemComplete(BaseModel):
    evidence_attachment: Optional[str] = Field(
        default=None,
        description="Actual evidence document, URL, or verified digest",
    )
    evidence_absent: bool = Field(
        default=False,
        description="Explicitly record item completion with absent evidence",
    )

    @field_validator("evidence_attachment")
    @classmethod
    def validate_evidence_attachment(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("Evidence attachment cannot be blank")
        if trimmed.lower() in _FABRICATED_EVIDENCE_PLACEHOLDERS:
            raise ValueError("Placeholder evidence strings are not allowed; provide real evidence")
        return trimmed

    def model_post_init(self, __context) -> None:
        if not self.evidence_absent and not self.evidence_attachment:
            raise ValueError(
                "Evidence attachment is required unless evidence_absent is explicitly set to true"
            )
        if self.evidence_absent:
            self.evidence_attachment = None

class AuditChecklistResponse(BaseModel):
    id: str
    template_name: str
    workflow_instance_id: Optional[str] = None
    status: Literal["in_progress", "completed"]
    completion_percentage: int
    created_at: datetime
    completed_at: Optional[datetime] = None
    items: List[AuditChecklistItemResponse] = []

    model_config = ConfigDict(from_attributes=True)
