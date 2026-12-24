"""Initial schema: workflow instances, definitions, context, metrics, logs, events.

Creates the six tables and seven indexes specified in the design document.

Revision ID: 0001
Revises:
Create Date: 2026-08-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TIMESTAMPTZ = sa.DateTime(timezone=True)
_UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    # --- parent table: every other table references this one -----------------
    op.create_table(
        "workflow_instances",
        sa.Column("workflow_id", _UUID, primary_key=True, nullable=False),
        sa.Column("workflow_type", sa.String(length=100), nullable=False),
        sa.Column("workflow_version", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="running"),
        sa.Column("current_node", sa.String(length=100), nullable=True),
        sa.Column("state_data", postgresql.JSONB(), nullable=False),
        sa.Column("input_parameters", postgresql.JSONB(), nullable=False),
        sa.Column("output_document", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("idx_workflow_status", "workflow_instances", ["status"])
    op.create_index("idx_workflow_type", "workflow_instances", ["workflow_type"])
    op.create_index("idx_workflow_created", "workflow_instances", ["created_at"])

    # --- versioned workflow definitions --------------------------------------
    op.create_table(
        "workflow_definitions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("workflow_type", sa.String(length=100), nullable=False),
        sa.Column("version", sa.String(length=20), nullable=False),
        sa.Column("graph_definition", postgresql.JSONB(), nullable=False),
        sa.Column("required_agent_roles", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("output_schema", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "workflow_type", "version", name="uq_workflow_definitions_type_version"
        ),
    )

    # --- context store entries -----------------------------------------------
    op.create_table(
        "workflow_context",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("workflow_id", _UUID, nullable=False),
        sa.Column("step_id", sa.String(length=100), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("created_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", _TIMESTAMPTZ, nullable=True),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow_instances.workflow_id"]),
        sa.UniqueConstraint(
            "workflow_id", "step_id", name="uq_workflow_context_workflow_step"
        ),
    )
    op.create_index("idx_context_workflow", "workflow_context", ["workflow_id"])
    # Partial index keeps the 30-day retention sweep cheap.
    op.create_index(
        "idx_context_expires",
        "workflow_context",
        ["expires_at"],
        postgresql_where=sa.text("expires_at IS NOT NULL"),
    )

    # --- execution metrics ----------------------------------------------------
    op.create_table(
        "execution_metrics",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("workflow_id", _UUID, nullable=False),
        sa.Column("agent_role", sa.String(length=100), nullable=False),
        sa.Column("task_type", sa.String(length=100), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("token_usage", sa.Integer(), nullable=False),
        sa.Column("tool_call_count", sa.Integer(), nullable=False),
        sa.Column("created_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow_instances.workflow_id"]),
    )
    op.create_index(
        "idx_metrics_agent_role",
        "execution_metrics",
        ["agent_role", "task_type", "created_at"],
    )

    # --- agent loop iteration logs -------------------------------------------
    op.create_table(
        "agent_loop_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("workflow_id", _UUID, nullable=False),
        sa.Column("agent_role", sa.String(length=100), nullable=False),
        sa.Column("iteration", sa.Integer(), nullable=False),
        sa.Column("input_data", postgresql.JSONB(), nullable=False),
        sa.Column("reasoning_trace", sa.Text(), nullable=False),
        sa.Column("selected_action", sa.String(length=200), nullable=False),
        sa.Column("output_data", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow_instances.workflow_id"]),
    )

    # --- monitoring events for replay ----------------------------------------
    op.create_table(
        "monitoring_events",
        sa.Column("event_id", _UUID, primary_key=True, nullable=False),
        sa.Column("workflow_id", _UUID, nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", _TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow_instances.workflow_id"]),
    )
    op.create_index(
        "idx_events_workflow_id", "monitoring_events", ["workflow_id", "created_at"]
    )


def downgrade() -> None:
    # Reverse order so foreign keys to workflow_instances are dropped first.
    op.drop_index("idx_events_workflow_id", table_name="monitoring_events")
    op.drop_table("monitoring_events")

    op.drop_table("agent_loop_logs")

    op.drop_index("idx_metrics_agent_role", table_name="execution_metrics")
    op.drop_table("execution_metrics")

    op.drop_index("idx_context_expires", table_name="workflow_context")
    op.drop_index("idx_context_workflow", table_name="workflow_context")
    op.drop_table("workflow_context")

    op.drop_table("workflow_definitions")

    op.drop_index("idx_workflow_created", table_name="workflow_instances")
    op.drop_index("idx_workflow_type", table_name="workflow_instances")
    op.drop_index("idx_workflow_status", table_name="workflow_instances")
    op.drop_table("workflow_instances")
