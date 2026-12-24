"""Monitoring API (Phase 10, Requirement 8).

Streams a workflow's progress over ``ws://host/ws/workflows/{workflow_id}``:

* on connection the client first receives the workflow's current state (8.4), then every
  event for that workflow as it happens (8.1, 8.3);
* each event goes to every client watching that workflow (8.2, 8.6) - stored first, so
  it is never broadcast without being replayable;
* a client that reconnects sends ``{"last_event_id": "<uuid>"}`` and receives, in order,
  every event it missed (8.5).

The MonitoringAPI is the Orchestrator's event emitter, so the Orchestrator is the single
producer feeding both the store and the live stream.

Connections need the Execution API's credentials - an ``X-API-Key`` or a bearer JWT,
in headers or, for browsers, as ``?api_key=`` / ``?token=`` - as agreed beyond
Requirement 8. An unknown workflow is closed with code 4404.
"""
from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import orjson
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from orchestrator.api.auth import check_credentials
from orchestrator.models.events import MonitoringEvent
from orchestrator.models.workflow import workflow_state_to_response

CLOSE_UNKNOWN_WORKFLOW = 4404


class _Connection:
    """One subscribed client: a queue of live events and the ids already sent."""

    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self.queue: asyncio.Queue[MonitoringEvent] = asyncio.Queue()
        self.delivered: set[str] = set()
        # Held for the initial state and for a replay, so live events wait their turn.
        self.send_lock = asyncio.Lock()

    async def send_event(self, event: MonitoringEvent) -> None:
        """Send an event unless this client already has it. Caller holds the lock."""
        if event.event_id in self.delivered:
            return
        await self.websocket.send_json(event.to_dict())
        self.delivered.add(event.event_id)


class MonitoringAPI:
    """WebSocket subscriptions per workflow, fed by the Orchestrator's events."""

    def __init__(self, event_store, state_persister) -> None:
        self.event_store = event_store
        self.state_persister = state_persister
        self.connections: dict[str, list[_Connection]] = {}  # workflow_id -> clients

    # ------------------------------------------------------------------ #
    # Producer side
    # ------------------------------------------------------------------ #
    async def emit_event(self, event: MonitoringEvent) -> None:
        """Store the event, then hand it to every client watching its workflow."""
        await self.event_store.store_event(event)
        for connection in list(self.connections.get(event.workflow_id, [])):
            connection.queue.put_nowait(event)

    # The Orchestrator's EventEmitter interface.
    emit = emit_event

    # ------------------------------------------------------------------ #
    # Client side
    # ------------------------------------------------------------------ #
    async def websocket_handler(self, websocket: WebSocket, workflow_id: str) -> None:
        if not _authenticated(websocket):
            await websocket.close()  # before accept: the handshake is refused
            return

        await websocket.accept()
        workflow_id = _normalise(workflow_id)
        connection = _Connection(websocket)
        # Registered before the state is read, so no event can fall between the two.
        if workflow_id is not None:
            self.connections.setdefault(workflow_id, []).append(connection)
        sender: asyncio.Task | None = None
        try:
            state = await self._current_state(workflow_id)
            if state is None:
                await websocket.close(code=CLOSE_UNKNOWN_WORKFLOW, reason="unknown workflow")
                return
            async with connection.send_lock:
                await websocket.send_json(state)  # always the first message
            sender = asyncio.create_task(self._send_live(connection))

            while True:
                message = _parse(await websocket.receive_text())
                if isinstance(message, dict) and "last_event_id" in message:
                    await self._replay(connection, workflow_id, message["last_event_id"])
        except WebSocketDisconnect:
            pass
        finally:
            self._unregister(workflow_id, connection)
            if sender is not None:
                sender.cancel()
                try:
                    await sender
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

    async def _current_state(self, workflow_id: str | None) -> dict[str, Any] | None:
        if workflow_id is None:
            return None
        state = await self.state_persister.load(workflow_id)
        if state is None:
            return None
        return workflow_state_to_response(state).model_dump(mode="json")

    async def _send_live(self, connection: _Connection) -> None:
        while True:
            event = await connection.queue.get()
            async with connection.send_lock:
                try:
                    await connection.send_event(event)
                except Exception:  # noqa: BLE001 - client gone; the handler cleans up
                    return

    async def _replay(
        self, connection: _Connection, workflow_id: str, last_event_id: Any
    ) -> None:
        """Send every stored event after the client's last one, oldest first.

        Live delivery waits while this runs, and events the client already received on
        this connection are not repeated.
        """
        async with connection.send_lock:
            missed = await self.event_store.get_events_after(
                workflow_id, str(last_event_id) if last_event_id is not None else None
            )
            for event in missed:
                await connection.send_event(event)

    def _unregister(self, workflow_id: str | None, connection: _Connection) -> None:
        clients = self.connections.get(workflow_id or "", [])
        if connection in clients:
            clients.remove(connection)
        if not clients:
            self.connections.pop(workflow_id or "", None)


def _authenticated(websocket: WebSocket) -> bool:
    authorization = websocket.headers.get("authorization", "")
    bearer = authorization[7:] if authorization.lower().startswith("bearer ") else None
    api_key = websocket.headers.get("x-api-key") or websocket.query_params.get("api_key")
    token = bearer or websocket.query_params.get("token")
    return check_credentials(api_key, token) is not None


def _normalise(workflow_id: str) -> str | None:
    """The canonical id, so clients and events agree on the key; None if malformed."""
    try:
        return str(UUID(workflow_id))
    except ValueError:
        return None


def _parse(text: str) -> Any:
    try:
        return orjson.loads(text)
    except orjson.JSONDecodeError:
        return None  # malformed client messages are ignored


router = APIRouter()


@router.websocket("/ws/workflows/{workflow_id}")
async def workflow_events(websocket: WebSocket, workflow_id: str) -> None:
    """Subscribe to a workflow's events (the MonitoringAPI comes from app state)."""
    await websocket.app.state.monitoring_api.websocket_handler(websocket, workflow_id)
