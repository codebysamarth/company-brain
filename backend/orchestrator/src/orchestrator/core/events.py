"""Event emission (Phase 6).

The Orchestrator emits an event at each state transition and around each agent
invocation. This module provides only the interface and an in-memory implementation;
the WebSocket Monitoring API that streams these to clients is Phase 10.
"""
from __future__ import annotations

from typing import Protocol

from orchestrator.models.events import MonitoringEvent


class EventEmitter(Protocol):
    """Anything that can receive orchestration events."""

    async def emit(self, event: MonitoringEvent) -> None:
        ...


class InMemoryEventEmitter:
    """Collects emitted events in order.

    Useful on its own for tests and for running without the monitoring stack; Phase 10
    supplies the emitter that broadcasts to WebSocket subscribers.
    """

    def __init__(self) -> None:
        self.events: list[MonitoringEvent] = []

    async def emit(self, event: MonitoringEvent) -> None:
        self.events.append(event)

    def events_of_type(self, event_type) -> list[MonitoringEvent]:
        return [e for e in self.events if e.event_type == event_type]

    def clear(self) -> None:
        self.events.clear()
