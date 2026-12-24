from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Dict, Optional
import uuid

from backend.app.core.config import settings


def redact_secret_text(text: str) -> str:
    """Scrub configured API keys and api_key query parameters from error/log strings."""
    if not text:
        return text
    cleaned = re.sub(r"([?&]api_key=)[^&\s\"']+", r"\1[REDACTED]", text, flags=re.IGNORECASE)
    for secret in (settings.TEAM_A_API_KEY, settings.TEAM_B_API_KEY, settings.JWT_SECRET_KEY):
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def adapt_team_b_workflow(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Anti-Corruption Layer: normalize Team 1b workflow payload to Team 1c contract
    (contracts/types/execution.ts: WorkflowInstance).
    """
    wf_id = str(raw.get("id") or raw.get("workflow_id") or raw.get("instance_id") or "")
    created_at = raw.get("created_at") or datetime.now(timezone.utc).isoformat()
    updated_at = raw.get("updated_at") or created_at
    output = raw.get("output")
    if output is None and raw.get("agent_outputs") is not None:
        output = raw.get("agent_outputs")

    input_parameters = raw.get("input_parameters")
    if input_parameters is None:
        input_parameters = {}
        if raw.get("workflow_version"):
            input_parameters["workflow_version"] = raw["workflow_version"]
        if raw.get("current_node"):
            input_parameters["current_node"] = raw["current_node"]
        if raw.get("step_count") is not None:
            input_parameters["step_count"] = raw["step_count"]

    return {
        "id": wf_id,
        "workflow_type": str(raw.get("workflow_type") or "unknown"),
        "status": str(raw.get("status") or "pending").lower(),
        "created_at": created_at,
        "updated_at": updated_at,
        "input_parameters": input_parameters,
        "output": output,
    }


def _snapshot_event_id(wf_id: str, status_val: str, node: str, raw: Dict[str, Any]) -> str:
    marker = raw.get("updated_at") or raw.get("step_count") or raw.get("created_at")
    if marker is not None:
        safe_marker = re.sub(r"[^a-zA-Z0-9_-]", "", str(marker))[:24]
        safe_node = re.sub(r"[^a-zA-Z0-9_-]", "", node)[:24] or "node"
        return f"evt-snap-{wf_id}-{status_val}-{safe_node}-{safe_marker}"
    return f"evt-snap-{uuid.uuid4().hex[:10]}"


def adapt_team_b_event(raw: Dict[str, Any], workflow_id: str) -> Optional[Dict[str, Any]]:
    """
    Anti-Corruption Layer: normalize Team 1b WebSocket/snapshot messages to Team 1c contract
    (contracts/types/websocket.ts: AgentEvent).

    Preserves running/pending/terminal state snapshots and avoids inventing unavailable
    tool names, durations, or iteration numbers.
    """
    if not isinstance(raw, dict):
        return None

    now_iso = datetime.now(timezone.utc).isoformat()
    resolved_wf_id = str(raw.get("workflow_id") or raw.get("id") or raw.get("instance_id") or workflow_id)

    # Handle Team 1b state snapshot messages (no event_type/type field)
    if "event_type" not in raw and "type" not in raw and "status" in raw:
        status_val = str(raw.get("status", "")).lower()
        raw_node = raw.get("current_node") or raw.get("agent_role")
        node = str(raw_node) if raw_node else "unknown"
        timestamp = str(raw.get("updated_at") or raw.get("created_at") or now_iso)
        ev_id = str(raw.get("event_id") or _snapshot_event_id(resolved_wf_id, status_val, node, raw))

        if status_val == "completed":
            return {
                "event_id": ev_id,
                "event_type": "workflow_completed",
                "workflow_id": resolved_wf_id,
                "agent_role": node,
                "timestamp": timestamp,
                "payload": {
                    "final_output": raw.get("agent_outputs") or raw.get("output") or {},
                    "snapshot": True,
                },
            }

        if status_val in ("failed", "cancelled"):
            err_msg = raw.get("error") or (
                "Workflow cancelled" if status_val == "cancelled" else "Workflow execution failed"
            )
            payload: Dict[str, Any] = {
                "error": str(err_msg),
                "status": status_val,
                "snapshot": True,
            }
            if raw_node:
                payload["failed_agent"] = str(raw_node)
            return {
                "event_id": ev_id,
                "event_type": "workflow_failed",
                "workflow_id": resolved_wf_id,
                "agent_role": node,
                "timestamp": timestamp,
                "payload": payload,
            }

        if status_val in ("running", "in_progress", "pending"):
            if raw_node:
                payload = {
                    "agent_id": str(raw.get("agent_id") or f"agent-{node.lower()}"),
                    "status": status_val,
                    "snapshot": True,
                }
                if isinstance(raw.get("step_count"), int):
                    payload["iteration"] = raw["step_count"]
                if raw.get("agent_outputs") is not None:
                    payload["agent_outputs"] = raw["agent_outputs"]
                return {
                    "event_id": ev_id,
                    "event_type": "agent_started",
                    "workflow_id": resolved_wf_id,
                    "agent_role": node,
                    "timestamp": timestamp,
                    "payload": payload,
                }

            return {
                "event_id": ev_id,
                "event_type": "state_transitioned",
                "workflow_id": resolved_wf_id,
                "agent_role": node,
                "timestamp": timestamp,
                "payload": {
                    "from_state": "snapshot",
                    "to_state": status_val,
                    "snapshot": True,
                },
            }

        return None

    raw_payload = raw.get("payload") if raw.get("payload") is not None else raw.get("data")
    if raw_payload is None:
        raw_payload = {}
    if not isinstance(raw_payload, dict):
        raw_payload = {"value": raw_payload}

    raw_type = str(raw.get("event_type") or raw.get("type") or "state_transitioned").lower()
    event_type = "state_transitioned" if raw_type == "bottleneck_detected" else raw_type

    agent_role = str(
        raw.get("agent_role")
        or raw.get("role")
        or raw.get("agent_name")
        or raw_payload.get("agent_role")
        or raw_payload.get("node")
        or raw_payload.get("step_id")
        or raw_payload.get("to_node")
        or raw_payload.get("from_node")
        or "unknown"
    )

    payload: Dict[str, Any] = dict(raw_payload)
    if event_type == "agent_started":
        if "agent_id" not in payload and agent_role != "unknown":
            payload["agent_id"] = f"agent-{agent_role.lower()}"
        if "iteration" not in payload and isinstance(raw_payload.get("step_count"), int):
            payload["iteration"] = raw_payload["step_count"]
    elif event_type == "agent_completed":
        if "agent_id" not in payload and agent_role != "unknown":
            payload["agent_id"] = f"agent-{agent_role.lower()}"
        if "iterations_total" not in payload and raw_payload.get("iterations") is not None:
            payload["iterations_total"] = raw_payload["iterations"]
        if not str(payload.get("output_summary") or "").strip():
            if str(raw_payload.get("summary") or "").strip():
                payload["output_summary"] = str(raw_payload["summary"])
            elif raw_payload.get("output") is not None and str(raw_payload.get("output")).strip():
                out_val = raw_payload["output"]
                payload["output_summary"] = (
                    out_val if isinstance(out_val, str) else str(out_val)[:240]
                )
            else:
                node_label = raw_payload.get("node") or agent_role
                status_label = raw_payload.get("status") or "completed"
                iters = payload.get("iterations_total", raw_payload.get("iterations", 1))
                payload["output_summary"] = (
                    f"Completed {node_label} (status: {status_label}, iterations: {iters})"
                )
    elif event_type == "workflow_completed":
        if "final_output" not in payload:
            resolved_output = (
                raw_payload.get("output_document")
                if raw_payload.get("output_document") is not None
                else raw_payload.get("result")
                if raw_payload.get("result") is not None
                else raw_payload.get("output")
                if raw_payload.get("output") is not None
                else raw_payload.get("agent_outputs")
            )
            payload["final_output"] = resolved_output if resolved_output is not None else {}
    elif event_type == "tool_invoked":
        if "tool_name" not in payload and raw_payload.get("tool") is not None:
            payload["tool_name"] = str(raw_payload["tool"])
    elif event_type == "tool_result_received":
        if "tool_name" not in payload and raw_payload.get("tool") is not None:
            payload["tool_name"] = str(raw_payload["tool"])
        if "output" not in payload:
            extracted_output = {
                k: v for k, v in raw_payload.items() if k not in ("tool_name", "tool", "duration_ms")
            }
            if extracted_output:
                payload["output"] = extracted_output
    elif event_type == "state_transitioned":
        if raw_type == "bottleneck_detected":
            payload["from_state"] = (
                payload.get("from_state")
                or payload.get("from_node")
                or payload.get("node")
                or agent_role
            )
            payload["to_state"] = (
                payload.get("to_state")
                or payload.get("to_node")
                or "bottleneck_flagged"
            )
            payload["bottleneck"] = True
        else:
            payload["from_state"] = payload.get("from_state") or payload.get("from_node") or "unknown"
            payload["to_state"] = payload.get("to_state") or payload.get("to_node") or "unknown"

    return {
        "event_id": str(raw.get("event_id") or raw.get("id") or f"evt-{uuid.uuid4().hex[:10]}"),
        "event_type": event_type,
        "workflow_id": resolved_wf_id,
        "agent_role": agent_role,
        "timestamp": str(raw.get("timestamp") or raw.get("created_at") or now_iso),
        "payload": payload,
    }


def extract_error_detail(status_code: int, body: Any) -> Dict[str, Any]:
    """Build a WorkflowError-compatible payload (status_code, error, description, detail)."""
    description = "Upstream execution service error"
    if isinstance(body, dict):
        description = str(
            body.get("detail")
            or body.get("description")
            or body.get("error")
            or body.get("message")
            or description
        )
    elif isinstance(body, str) and body.strip():
        description = body.strip()

    safe_desc = redact_secret_text(description)
    return {
        "status_code": status_code,
        "error": f"HTTP {status_code}",
        "description": safe_desc,
        "detail": safe_desc,
    }
