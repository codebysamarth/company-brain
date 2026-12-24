"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-03 08:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "role_permissions",
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("permission", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("role", "permission"),
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=False)

    op.create_table(
        "risk_registers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("likelihood", sa.Integer(), nullable=False),
        sa.Column("impact", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("mitigation_strategy", sa.Text(), nullable=False),
        sa.Column("risk_owner", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("associated_workflow_type", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "vendor_evaluations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("vendor_name", sa.String(length=255), nullable=False),
        sa.Column("compliance_score", sa.Integer(), nullable=False),
        sa.Column("cost_score", sa.Integer(), nullable=False),
        sa.Column("capability_score", sa.Integer(), nullable=False),
        sa.Column("reliability_score", sa.Integer(), nullable=False),
        sa.Column("weight_compliance", sa.Integer(), nullable=False),
        sa.Column("weight_cost", sa.Integer(), nullable=False),
        sa.Column("weight_capability", sa.Integer(), nullable=False),
        sa.Column("weight_reliability", sa.Integer(), nullable=False),
        sa.Column("weighted_total", sa.Float(), nullable=False),
        sa.Column("recommendation", sa.Text(), nullable=True),
        sa.Column("evaluator_id", sa.String(length=36), nullable=True),
        sa.Column("completed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["evaluator_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_vendor_evaluations_session_id", "vendor_evaluations", ["session_id"], unique=False)

    op.create_table(
        "audit_checklists",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("template_name", sa.String(length=255), nullable=False),
        sa.Column("workflow_instance_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("completion_percentage", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_checklists_workflow_instance_id", "audit_checklists", ["workflow_instance_id"], unique=False)

    op.create_table(
        "audit_checklist_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("checklist_id", sa.String(length=36), nullable=False),
        sa.Column("item_order", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("required_evidence_type", sa.String(length=255), nullable=False),
        sa.Column("assignee", sa.String(length=255), nullable=False),
        sa.Column("is_sequential", sa.Boolean(), nullable=False),
        sa.Column("completion_status", sa.String(length=50), nullable=False),
        sa.Column("completed_by", sa.String(length=36), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_attachment", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["checklist_id"], ["audit_checklists.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["completed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("checklist_id", "item_order", name="uq_checklist_item_order"),
    )
    op.create_index("ix_audit_checklist_items_checklist_id", "audit_checklist_items", ["checklist_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_audit_checklist_items_checklist_id", table_name="audit_checklist_items")
    op.drop_table("audit_checklist_items")
    op.drop_index("ix_audit_checklists_workflow_instance_id", table_name="audit_checklists")
    op.drop_table("audit_checklists")
    op.drop_index("ix_vendor_evaluations_session_id", table_name="vendor_evaluations")
    op.drop_table("vendor_evaluations")
    op.drop_table("risk_registers")
    op.drop_index("ix_refresh_tokens_token_hash", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_table("role_permissions")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_table("users")
