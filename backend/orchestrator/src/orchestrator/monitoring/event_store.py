"""Monitoring event store (Phase 10, Requirement 8.5).

Every monitoring event is written to ``monitoring_events`` before it is broadcast, so a
client that reconnects can be sent exactly what it missed.

The schema fixes ``event_id`` as a random UUID, which carries no order, so the order of
events comes from ``created_at``. The store gives every event a strictly increasing
timestamp - nudged forward by a microsecond whenever the clock has not moved - and
stamps that same value on the event clients receive. Replay "after an event" is then a
plain range scan on the ``(workflow_id, created_at)`` index.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from uuid import UUID

import orjson

from orchestrator.models.events import MonitoringEvent, MonitoringEventType

_TICK = timedelta(microseconds=1)


class EventStore:
    """Persists monitoring events and returns them in the order they happened."""

    def __init__(self, pg_pool) -> None:
        self.pg_pool = pg_pool
        self._last: datetime | None = None
        self._loaded = False
        # Serialises timestamp assignment with the insert, so order of storage is
        # order of timestamps even when several workflows emit at once.
        self._lock = asyncio.Lock()

    async def store_event(self, event: MonitoringEvent) -> MonitoringEvent:
        """Persist an event, giving it the next timestamp in sequence."""
        async with self._lock:
            async with self.pg_pool.acquire() as conn:
                if not self._loaded:
                    # Continue after anything already stored, even across a restart.
                    self._last = await conn.fetchval(
                        "SELECT max(created_at) FROM monitoring_events"
                    )
                    self._loaded = True
                timestamp = event.timestamp
                if self._last is not None and timestamp <= self._last:
                    timestamp = self._last + _TICK
                event.timestamp = timestamp
                await conn.execute(
                    """
                    INSERT INTO monitoring_events
                        (event_id, workflow_id, event_type, payload, created_at)
                    VALUES ($1::uuid, $2::uuid, $3, $4::jsonb, $5)
                    """,
                    event.event_id,
                    event.workflow_id,
                    event.event_type.value,
                    orjson.dumps(event.payload).decode(),
                    timestamp,
                )
                self._last = timestamp
        return event

    async def get_events_after(
        self, workflow_id: str, after_event_id: str | None
    ) -> list[MonitoringEvent]:
        """Events of a workflow later than the given one, oldest first.

        When the given event is not one of this workflow's (or no id is given), the
        workflow's whole history is returned, so a reconnecting client never misses an
        event because its cursor was unrecognised.
        """
        async with self.pg_pool.acquire() as conn:
            after = None
            if after_event_id is not None and _is_uuid(after_event_id):
                after = await conn.fetchval(
                    """
                    SELECT created_at FROM monitoring_events
                     WHERE event_id = $1::uuid AND workflow_id = $2::uuid
                    """,
                    after_event_id,
                    workflow_id,
                )
            rows = await conn.fetch(
                """
                SELECT event_id::text AS event_id, event_type,
                       workflow_id::text AS workflow_id, payload, created_at
                  FROM monitoring_events
                 WHERE workflow_id = $1::uuid
                   AND ($2::timestamptz IS NULL OR created_at > $2)
                 ORDER BY created_at, event_id
                """,
                workflow_id,
                after,
            )
        return [
            MonitoringEvent(
                event_id=row["event_id"],
                event_type=MonitoringEventType(row["event_type"]),
                workflow_id=row["workflow_id"],
                timestamp=row["created_at"],
                payload=orjson.loads(row["payload"]),
            )
            for row in rows
        ]


def _is_uuid(value: str) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return True
