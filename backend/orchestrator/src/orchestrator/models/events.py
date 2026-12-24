"""Monitoring event models (Phase 2).

These are the events the Monitoring API streams over WebSockets and persists for
replay (Requirement 8). The design document sketches ``MonitoringEvent`` as a bare
dataclass; it is a Pydantic model here because Phase 10 serialises every event to
JSON, and ``to_dict()`` is kept so the design's call sites read unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class MonitoringEventType(str, Enum):
    """Every event type the Monitoring API emits (Requirement 8.3).

    Property 28 requires each workflow lifecycle occurrence to emit the matching
    ``event_type``.
    """

    AGENT_STARTED = "agent_started"
    AGENT_COMPLETED = "agent_completed"
    TOOL_INVOKED = "tool_invoked"
    TOOL_RESULT_RECEIVED = "tool_result_received"
    STATE_TRANSITIONED = "state_transitioned"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"
    BOTTLENECK_DETECTED = "bottleneck_detected"


def _new_event_id() -> str:
    return str(uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MonitoringEvent(BaseModel):
    """A single observable occurrence within a workflow instance.

    ``event_id`` doubles as the replay cursor: a reconnecting client sends the last
    one it saw and receives everything after it (Requirement 8.5 / Property 30).
    """

    event_id: str = Field(default_factory=_new_event_id)
    event_type: MonitoringEventType
    workflow_id: str
    timestamp: datetime = Field(default_factory=_utcnow)
    payload: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe representation for WebSocket delivery and event storage."""
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "workflow_id": self.workflow_id,
            "timestamp": self.timestamp.isoformat(),
            "payload": self.payload,
        }
