"""SQLAlchemy persistence layer (Phase 2).

A 1:1 translation of the PostgreSQL schema in the design document: six tables and
seven indexes. ``Base.metadata`` is what Alembic's ``target_metadata`` points at, so
this module is the canonical definition of the schema and migrations are generated
and checked against it.

Naming note: the table below for ``workflow_definitions`` is ``WorkflowDefinitionRecord``
so it does not collide with the domain dataclass ``models.workflow.WorkflowDefinition``,
which holds a live compiled graph rather than a stored row.

Foreign keys are left with the document's default delete behaviour (no ``ON DELETE``
clause). The 30-day retention purge (Requirement 4.4) therefore has to remove child
rows explicitly - see the open question raised in the Week 2 report.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base; ``Base.metadata`` is the schema Alembic manages."""


# Reusable column types matching the document's DDL.
_TIMESTAMPTZ = DateTime(timezone=True)
_UUID = PGUUID(as_uuid=True)


class WorkflowInstance(Base):
    """A running or finished workflow (``workflow_instances``).

    ``state_data`` persists the full WorkflowState at every transition so workflows
    are resumable after a restart (Requirement 2.2).
    """

    __tablename__ = "workflow_instances"

    workflow_id: Mapped[UUID] = mapped_column(_UUID, primary_key=True)
    workflow_type: Mapped[str] = mapped_column(String(100), nullable=False)
    workflow_version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="running"
    )
    current_node: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    input_parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    output_document: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("idx_workflow_status", "status"),
        Index("idx_workflow_type", "workflow_type"),
        Index("idx_workflow_created", "created_at"),
    )


class WorkflowDefinitionRecord(Base):
    """A versioned workflow definition (``workflow_definitions``).

    The unique ``(workflow_type, version)`` pair is what lets an in-progress instance
    keep executing its original version while a new one is deployed
    (Requirement 2.5 / Property 8).
    """

    __tablename__ = "workflow_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_type: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    graph_definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    required_agent_roles: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("workflow_type", "version", name="uq_workflow_definitions_type_version"),
    )


class WorkflowContext(Base):
    """One Context Store entry (``workflow_context``).

    Keyed by ``(workflow_id, step_id)`` - the composite key Property 12 round-trips.
    ``token_count`` is stored per entry so the 128,000-token ceiling can be enforced
    without re-tokenising the whole context (Requirement 4.3).
    """

    __tablename__ = "workflow_context"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[UUID] = mapped_column(
        _UUID, ForeignKey("workflow_instances.workflow_id"), nullable=False
    )
    step_id: Mapped[str] = mapped_column(String(100), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(_TIMESTAMPTZ, nullable=True)

    __table_args__ = (
        UniqueConstraint("workflow_id", "step_id", name="uq_workflow_context_workflow_step"),
        Index("idx_context_workflow", "workflow_id"),
        # Partial index: only rows with a retention deadline are indexed, keeping the
        # 30-day purge sweep cheap.
        Index(
            "idx_context_expires",
            "expires_at",
            postgresql_where=text("expires_at IS NOT NULL"),
        ),
    )


class ExecutionMetric(Base):
    """Per-invocation metrics feeding bottleneck detection (``execution_metrics``).

    Persisted so the p95 threshold survives a restart (Requirement 10.4 / Property 32).
    """

    __tablename__ = "execution_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[UUID] = mapped_column(
        _UUID, ForeignKey("workflow_instances.workflow_id"), nullable=False
    )
    agent_role: Mapped[str] = mapped_column(String(100), nullable=False)
    task_type: Mapped[str] = mapped_column(String(100), nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    token_usage: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_call_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("idx_metrics_agent_role", "agent_role", "task_type", "created_at"),
    )


class AgentLoopLog(Base):
    """One logged agent-loop iteration (``agent_loop_logs``).

    All four content columns are NOT NULL, which is what Property 18 checks.
    """

    __tablename__ = "agent_loop_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[UUID] = mapped_column(
        _UUID, ForeignKey("workflow_instances.workflow_id"), nullable=False
    )
    agent_role: Mapped[str] = mapped_column(String(100), nullable=False)
    iteration: Mapped[int] = mapped_column(Integer, nullable=False)
    input_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reasoning_trace: Mapped[str] = mapped_column(Text, nullable=False)
    selected_action: Mapped[str] = mapped_column(String(200), nullable=False)
    output_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )


class MonitoringEventRecord(Base):
    """A persisted monitoring event (``monitoring_events``).

    Stored before broadcast so a reconnecting client can replay anything it missed
    (Requirement 8.5). The index is ordered by ``(workflow_id, created_at)`` to make
    that replay query a range scan.
    """

    __tablename__ = "monitoring_events"

    event_id: Mapped[UUID] = mapped_column(_UUID, primary_key=True)
    workflow_id: Mapped[UUID] = mapped_column(
        _UUID, ForeignKey("workflow_instances.workflow_id"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMPTZ, nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("idx_events_workflow_id", "workflow_id", "created_at"),)
