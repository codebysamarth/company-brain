import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from backend.app.db.session import Base

class RiskRegister(Base):
    __tablename__ = "risk_registers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=False)
    likelihood = Column(Integer, nullable=False)  # 1 to 5
    impact = Column(Integer, nullable=False)      # 1 to 5
    score = Column(Integer, nullable=False)       # likelihood * impact (1 to 25)
    mitigation_strategy = Column(Text, nullable=False)
    risk_owner = Column(String(255), nullable=False)
    status = Column(String(50), nullable=False, default="identified")  # identified | mitigating | resolved | accepted
    associated_workflow_type = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

class VendorEvaluation(Base):
    __tablename__ = "vendor_evaluations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(36), nullable=False, index=True)
    vendor_name = Column(String(255), nullable=False)
    compliance_score = Column(Integer, nullable=False)      # 0 to 100
    cost_score = Column(Integer, nullable=False)            # 0 to 100
    capability_score = Column(Integer, nullable=False)      # 0 to 100
    reliability_score = Column(Integer, nullable=False)     # 0 to 100
    weight_compliance = Column(Integer, nullable=False, default=25)
    weight_cost = Column(Integer, nullable=False, default=25)
    weight_capability = Column(Integer, nullable=False, default=25)
    weight_reliability = Column(Integer, nullable=False, default=25)
    weighted_total = Column(Float, nullable=False)
    recommendation = Column(Text, nullable=True)
    evaluator_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    evaluator = relationship("User")

class AuditChecklist(Base):
    __tablename__ = "audit_checklists"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    template_name = Column(String(255), nullable=False)
    workflow_instance_id = Column(String(255), nullable=True, index=True)
    status = Column(String(50), nullable=False, default="in_progress")  # in_progress | completed
    completion_percentage = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    items = relationship("AuditChecklistItem", back_populates="checklist", cascade="all, delete-orphan", order_by="AuditChecklistItem.item_order")

class AuditChecklistItem(Base):
    __tablename__ = "audit_checklist_items"
    __table_args__ = (
        UniqueConstraint("checklist_id", "item_order", name="uq_checklist_item_order"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    checklist_id = Column(String(36), ForeignKey("audit_checklists.id", ondelete="CASCADE"), nullable=False, index=True)
    item_order = Column(Integer, nullable=False)
    description = Column(Text, nullable=False)
    required_evidence_type = Column(String(255), nullable=False)
    assignee = Column(String(255), nullable=False)
    is_sequential = Column(Boolean, default=False, nullable=False)
    completion_status = Column(String(50), default="pending", nullable=False)  # pending | completed
    completed_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    evidence_attachment = Column(Text, nullable=True)

    checklist = relationship("AuditChecklist", back_populates="items")
    completed_by_user = relationship("User")
