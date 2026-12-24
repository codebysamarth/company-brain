"""Typed data models shared across subsystems (Phase 2).

Two layers:

* Domain models (``workflow``, ``agent``, ``tool``, ``events``) - the TypedDict
  LangGraph state channel, the Pydantic API/tool/event models, and the enums that
  fix the vocabulary for the whole system.
* Persistence models (``db``) - the SQLAlchemy tables Alembic manages.
"""

from orchestrator.models.agent import (
    AgentExecutionStatus,
    AgentLoopStep,
    AgentOutput,
    AgentRole,
    IterationLog,
    TaskPayload,
)
from orchestrator.models.db import (
    AgentLoopLog,
    Base,
    ExecutionMetric,
    MonitoringEventRecord,
    WorkflowContext,
    WorkflowDefinitionRecord,
    WorkflowInstance,
)
from orchestrator.models.events import MonitoringEvent, MonitoringEventType
from orchestrator.models.tool import ToolCategory, ToolDefinition, ToolError
from orchestrator.models.workflow import (
    CreateWorkflowRequest,
    WorkflowDefinition,
    WorkflowListFilter,
    WorkflowResponse,
    WorkflowState,
    WorkflowStateResponse,
    WorkflowStatus,
    WorkflowType,
    workflow_state_to_response,
)

__all__ = [
    # workflow
    "CreateWorkflowRequest",
    "WorkflowDefinition",
    "WorkflowListFilter",
    "WorkflowResponse",
    "WorkflowState",
    "WorkflowStateResponse",
    "WorkflowStatus",
    "WorkflowType",
    "workflow_state_to_response",
    # agent
    "AgentExecutionStatus",
    "AgentLoopStep",
    "AgentOutput",
    "AgentRole",
    "IterationLog",
    "TaskPayload",
    # tool
    "ToolCategory",
    "ToolDefinition",
    "ToolError",
    # events
    "MonitoringEvent",
    "MonitoringEventType",
    # persistence
    "AgentLoopLog",
    "Base",
    "ExecutionMetric",
    "MonitoringEventRecord",
    "WorkflowContext",
    "WorkflowDefinitionRecord",
    "WorkflowInstance",
]
