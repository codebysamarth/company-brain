import asyncio
import inspect
import json
import logging
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

import httpx
import websockets
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.rbac import (
    ADMIN_ONLY_WORKFLOW_TYPES,
    enforce_workflow_trigger_permissions as _enforce_workflow_trigger_permissions,
    get_permissions_for_role,
    require_permissions,
)
from backend.app.core.security import decode_access_token
from backend.app.db.session import get_db
from backend.app.mocks.simulation_engine import simulation_engine
from backend.app.models.auth import User
from backend.app.services.team_adapters import (
    adapt_team_b_event,
    adapt_team_b_workflow,
    extract_error_detail,
    redact_secret_text,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workflows", tags=["Workflow Execution & Monitoring"])

# In-memory event replay buffer per workflow_id (supports Property 11 replay on reconnect)
_live_event_history: Dict[str, List[Dict[str, Any]]] = {}
_MAX_WORKFLOW_EVENTS = 500


class CreateWorkflowRequest(BaseModel):
    workflow_type: str
    input_parameters: Dict[str, Any] = {}


def _team_b_headers() -> Dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if settings.TEAM_B_API_KEY:
        headers["X-API-Key"] = settings.TEAM_B_API_KEY
    return headers


def _record_event(workflow_id: str, event: Dict[str, Any]) -> None:
    events = _live_event_history.setdefault(workflow_id, [])
    if not any(e.get("event_id") == event.get("event_id") for e in events):
        events.append(event)
        if len(events) > _MAX_WORKFLOW_EVENTS:
            del events[: len(events) - _MAX_WORKFLOW_EVENTS]


def _get_events_since(workflow_id: str, last_event_id: Optional[str] = None) -> List[Dict[str, Any]]:
    events = _live_event_history.get(workflow_id, [])
    if not last_event_id:
        return list(events)
    for idx, ev in enumerate(events):
        if ev.get("event_id") == last_event_id:
            return list(events[idx + 1 :])
    return list(events)


def _get_events_before(
    events: List[Dict[str, Any]],
    before_event_id: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    if not before_event_id:
        return list(events[-limit:])
    for idx, ev in enumerate(events):
        if ev.get("event_id") == before_event_id:
            start = max(0, idx - limit)
            return list(events[start:idx])
    return []


def _use_live_team_b() -> bool:
    return bool(settings.USE_LIVE_TEAM_B)


def _check_live_team_b_config() -> Optional[JSONResponse]:
    if not settings.TEAM_B_URL or not settings.TEAM_B_API_KEY:
        err = extract_error_detail(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Team 1b Execution API is not configured (missing TEAM_B_URL or TEAM_B_API_KEY).",
        )
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=err)
    return None


async def _fetch_live_workflow_snapshot(workflow_id: str) -> Optional[Dict[str, Any]]:
    """Fetch current workflow state from Team 1b REST API as a safe snapshot/replay fallback."""
    if not settings.TEAM_B_URL or not settings.TEAM_B_API_KEY:
        return None
    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows/{workflow_id}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.get(url, headers=_team_b_headers())
            if resp.status_code == 200:
                return resp.json()
        except httpx.HTTPError as exc:
            logger.warning(
                "Snapshot fetch failed for workflow %s: %s",
                workflow_id,
                redact_secret_text(str(exc)),
            )
    return None


async def _enforce_live_workflow_trigger_permissions(
    workflow_id: str,
    current_user: User,
    db: Session,
) -> None:
    snapshot = await _fetch_live_workflow_snapshot(workflow_id)
    if snapshot and snapshot.get("workflow_type"):
        _enforce_workflow_trigger_permissions(str(snapshot["workflow_type"]), current_user, db)
        return

    user_perms = set(get_permissions_for_role(current_user.role, db))
    if "workflows:trigger_all" not in user_perms:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to verify workflow type and permissions with orchestration service",
        )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workflow(
    req: CreateWorkflowRequest,
    current_user: User = Depends(require_permissions("workflows:trigger")),
    db: Session = Depends(get_db),
):
    """Trigger a new workflow instance on Team 1b Execution API (or mock engine)."""
    _enforce_workflow_trigger_permissions(req.workflow_type, current_user, db)
    if not _use_live_team_b():
        instance = simulation_engine.get_or_create_workflow(
            workflow_type=req.workflow_type,
            input_params=req.input_parameters,
        )
        simulation_engine.start_background_simulation(instance.id, delay_between_steps=0.1)
        return instance.model_dump()

    if (cfg_err := _check_live_team_b_config()) is not None:
        return cfg_err

    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.post(url, json=req.model_dump(), headers=_team_b_headers())
        except httpx.HTTPError as exc:
            err = extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc)))
            return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content=err)

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        err = extract_error_detail(resp.status_code, body)
        return JSONResponse(status_code=resp.status_code, content=err)

    return adapt_team_b_workflow(resp.json())


@router.get("")
async def list_workflows(
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """List workflow instances from Team 1b Execution API (or mock engine)."""
    if not _use_live_team_b():
        return [wf.model_dump() for wf in simulation_engine.workflows.values()]

    if (cfg_err := _check_live_team_b_config()) is not None:
        return cfg_err

    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.get(url, headers=_team_b_headers())
        except httpx.HTTPError as exc:
            err = extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc)))
            return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content=err)

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return JSONResponse(status_code=resp.status_code, content=extract_error_detail(resp.status_code, body))

    raw_items = resp.json()
    if isinstance(raw_items, list):
        return [adapt_team_b_workflow(item) for item in raw_items]
    return []


@router.get("/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """Get workflow instance state & outputs from Team 1b Execution API."""
    if not _use_live_team_b():
        if workflow_id not in simulation_engine.workflows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Workflow '{workflow_id}' not found")
        return simulation_engine.workflows[workflow_id].model_dump()

    if (cfg_err := _check_live_team_b_config()) is not None:
        return cfg_err

    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows/{workflow_id}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.get(url, headers=_team_b_headers())
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc))),
            )

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return JSONResponse(status_code=resp.status_code, content=extract_error_detail(resp.status_code, body))

    return adapt_team_b_workflow(resp.json())


@router.post("/{workflow_id}/cancel")
async def cancel_workflow(
    workflow_id: str,
    current_user: User = Depends(require_permissions("workflows:cancel")),
):
    """Cancel a running workflow instance on Team 1b Execution API."""
    if not _use_live_team_b():
        if workflow_id not in simulation_engine.workflows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Workflow '{workflow_id}' not found")
        existing = simulation_engine.workflows[workflow_id]
        if existing.status in ("completed", "failed", "cancelled"):
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content=extract_error_detail(
                    status.HTTP_409_CONFLICT,
                    f"Workflow '{workflow_id}' is already {existing.status}",
                ),
            )
        instance = await simulation_engine.cancel_workflow(workflow_id)
        return instance.model_dump()

    if (cfg_err := _check_live_team_b_config()) is not None:
        return cfg_err

    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows/{workflow_id}/cancel"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.post(url, json={}, headers=_team_b_headers())
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc))),
            )

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return JSONResponse(status_code=resp.status_code, content=extract_error_detail(resp.status_code, body))

    return adapt_team_b_workflow(resp.json())


@router.post("/{workflow_id}/resume")
async def resume_workflow(
    workflow_id: str,
    current_user: User = Depends(require_permissions("workflows:trigger")),
    db: Session = Depends(get_db),
):
    """Resume a failed or stopped workflow instance on Team 1b Execution API (or mock engine)."""
    if not _use_live_team_b():
        if workflow_id not in simulation_engine.workflows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Workflow '{workflow_id}' not found")
        existing = simulation_engine.workflows[workflow_id]
        _enforce_workflow_trigger_permissions(existing.workflow_type, current_user, db)
        if existing.status not in ("failed", "cancelled"):
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content=extract_error_detail(
                    status.HTTP_409_CONFLICT,
                    f"Workflow '{workflow_id}' cannot be resumed from status '{existing.status}'",
                ),
            )
        instance = await simulation_engine.resume_workflow(workflow_id)
        return instance.model_dump()

    if (cfg_err := _check_live_team_b_config()) is not None:
        return cfg_err

    await _enforce_live_workflow_trigger_permissions(workflow_id, current_user, db)

    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows/{workflow_id}/resume"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.post(url, json={}, headers=_team_b_headers())
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc))),
            )

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return JSONResponse(status_code=resp.status_code, content=extract_error_detail(resp.status_code, body))

    return adapt_team_b_workflow(resp.json())


@router.post("/{workflow_id}/restart", status_code=status.HTTP_201_CREATED)
async def restart_workflow(
    workflow_id: str,
    current_user: User = Depends(require_permissions("workflows:trigger")),
    db: Session = Depends(get_db),
):
    """Restart a workflow as a new instance with the same inputs on Team 1b Execution API (or mock engine)."""
    if not _use_live_team_b():
        if workflow_id not in simulation_engine.workflows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Workflow '{workflow_id}' not found")
        existing = simulation_engine.workflows[workflow_id]
        _enforce_workflow_trigger_permissions(existing.workflow_type, current_user, db)
        instance = await simulation_engine.restart_workflow(workflow_id)
        return instance.model_dump()

    if (cfg_err := _check_live_team_b_config()) is not None:
        return cfg_err

    await _enforce_live_workflow_trigger_permissions(workflow_id, current_user, db)

    url = f"{settings.TEAM_B_URL.rstrip('/')}/workflows/{workflow_id}/restart"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.post(url, json={}, headers=_team_b_headers())
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc))),
            )

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return JSONResponse(status_code=resp.status_code, content=extract_error_detail(resp.status_code, body))

    return adapt_team_b_workflow(resp.json())


@router.get("/{workflow_id}/events")
async def get_workflow_events(
    workflow_id: str,
    last_event_id: Optional[str] = None,
    before_event_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """
    Return buffered adapted events for a workflow.
    Supports delta replay via last_event_id and backward pagination within the
    500-event buffer via before_event_id + limit.
    """
    if not _use_live_team_b():
        if before_event_id:
            all_events = [ev.model_dump() for ev in simulation_engine.get_events_since(workflow_id)]
            return _get_events_before(all_events, before_event_id=before_event_id, limit=limit)
        return [ev.model_dump() for ev in simulation_engine.get_events_since(workflow_id, last_event_id)][-limit:]

    if before_event_id:
        return _get_events_before(
            _live_event_history.get(workflow_id, []),
            before_event_id=before_event_id,
            limit=limit,
        )

    events = _get_events_since(workflow_id, last_event_id)
    if not events and not last_event_id:
        raw_snapshot = await _fetch_live_workflow_snapshot(workflow_id)
        if raw_snapshot:
            snap_event = adapt_team_b_event(raw_snapshot, workflow_id)
            if snap_event:
                _record_event(workflow_id, snap_event)
                events = [snap_event]
    return events[-limit:]


def _build_team_b_ws_url(workflow_id: str) -> str:
    parsed = urlparse(settings.TEAM_B_URL)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    base = f"{scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
    url = f"{base}/ws/workflows/{workflow_id}"
    if settings.TEAM_B_API_KEY:
        url += f"?api_key={settings.TEAM_B_API_KEY}"
    return url


@router.websocket("/{workflow_id}/events")
async def workflow_events_ws(
    websocket: WebSocket,
    workflow_id: str,
    token: Optional[str] = Query(None),
    last_event_id: Optional[str] = Query(None),
):
    """
    Authenticated WebSocket stream bridging Team 1b Monitoring WebSocket (or mock engine)
    to Team 1c Frontend using the normalized AgentEvent contract and last_event_id replay.
    """
    claims = decode_access_token(token) if token else None
    if not claims or "workflows:view" not in (claims.get("permissions") or []):
        await websocket.close(code=1008, reason="Valid JWT access token with workflows:view permission required")
        return

    await websocket.accept()
    sent_event_ids: Set[str] = set()

    async def send_once(event: Dict[str, Any]) -> None:
        ev_id = str(event.get("event_id") or "")
        if ev_id and ev_id in sent_event_ids:
            return
        if ev_id:
            sent_event_ids.add(ev_id)
        await websocket.send_text(json.dumps(event))

    if not _use_live_team_b():
        await simulation_engine.register_connection(workflow_id, websocket, sender=send_once)
        try:
            initial_events = simulation_engine.get_events_since(workflow_id, last_event_id)
            if initial_events:
                for ev in initial_events:
                    await send_once(ev.model_dump())
            elif workflow_id in simulation_engine.workflows and not last_event_id:
                snap = adapt_team_b_event(
                    simulation_engine.workflows[workflow_id].model_dump(),
                    workflow_id,
                )
                if snap:
                    await send_once(snap)

            while True:
                raw_data = await websocket.receive_text()
                try:
                    data = json.loads(raw_data)
                    req_last_id = data.get("last_event_id")
                    if req_last_id:
                        for missed_ev in simulation_engine.get_events_since(workflow_id, req_last_id):
                            await send_once(missed_ev.model_dump())
                except json.JSONDecodeError:
                    pass
        except WebSocketDisconnect:
            pass
        finally:
            simulation_engine.unregister_connection(workflow_id, websocket)
        return

    if not settings.TEAM_B_URL or not settings.TEAM_B_API_KEY:
        await websocket.close(code=1011, reason="Team 1b integration is not configured")
        return

    # Deliver buffered events (or replay delta) and current workflow state snapshot on connect
    buffered = _get_events_since(workflow_id, last_event_id)
    for ev in buffered:
        await send_once(ev)

    snapshot_raw = await _fetch_live_workflow_snapshot(workflow_id)
    if snapshot_raw:
        snap_event = adapt_team_b_event(snapshot_raw, workflow_id)
        if snap_event:
            _record_event(workflow_id, snap_event)
            await send_once(snap_event)

    upstream_url = _build_team_b_ws_url(workflow_id)
    connect_kwargs: Dict[str, Any] = {"open_timeout": 10}
    if settings.TEAM_B_API_KEY:
        header_kw = (
            "additional_headers"
            if "additional_headers" in inspect.signature(websockets.connect).parameters
            else "extra_headers"
        )
        connect_kwargs[header_kw] = {"X-API-Key": settings.TEAM_B_API_KEY}

    try:
        async with websockets.connect(upstream_url, **connect_kwargs) as upstream_ws:
            if last_event_id:
                try:
                    await upstream_ws.send(json.dumps({"last_event_id": last_event_id}))
                except Exception:
                    pass

            async def pump_upstream():
                async for raw_msg in upstream_ws:
                    try:
                        parsed = json.loads(raw_msg)
                        adapted = adapt_team_b_event(parsed, workflow_id)
                        if adapted:
                            _record_event(workflow_id, adapted)
                            await send_once(adapted)
                    except Exception as exc:
                        logger.warning(
                            "Failed to adapt Team 1b WS message: %s",
                            redact_secret_text(str(exc)),
                        )

            async def pump_client():
                while True:
                    raw_data = await websocket.receive_text()
                    try:
                        data = json.loads(raw_data)
                        req_last_id = data.get("last_event_id")
                        if req_last_id:
                            # Forward replay request to upstream if supported
                            try:
                                await upstream_ws.send(json.dumps({"last_event_id": req_last_id}))
                            except Exception:
                                pass

                            # Replay from Team 1c buffer and fall back to current workflow snapshot if empty
                            missed = _get_events_since(workflow_id, req_last_id)
                            if missed:
                                for ev in missed:
                                    await send_once(ev)
                            else:
                                latest_raw = await _fetch_live_workflow_snapshot(workflow_id)
                                if latest_raw:
                                    snap_ev = adapt_team_b_event(latest_raw, workflow_id)
                                    if snap_ev:
                                        _record_event(workflow_id, snap_ev)
                                        await send_once(snap_ev)
                    except json.JSONDecodeError:
                        pass

            upstream_task = asyncio.create_task(pump_upstream())
            client_task = asyncio.create_task(pump_client())
            done, pending = await asyncio.wait(
                [upstream_task, client_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except WebSocketDisconnect:
        logger.info("Frontend disconnected from workflow %s stream", workflow_id)
    except Exception as exc:
        logger.warning(
            "Team 1b WS bridge error for %s: %s",
            workflow_id,
            redact_secret_text(str(exc)),
        )
        try:
            await websocket.close(code=1011, reason="Upstream WebSocket error")
        except Exception:
            pass
