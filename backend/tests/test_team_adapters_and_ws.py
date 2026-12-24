from __future__ import annotations

import json
import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.api.v1 import workflows as workflows_api
from backend.app.core.config import settings
from backend.app.mocks.simulation_engine import AgentEvent, simulation_engine
from backend.app.services.team_adapters import adapt_team_b_event, adapt_team_b_workflow


def test_team_b_workflow_adapter_maps_fields():
    raw = {
        "workflow_id": "wf-team-b-01",
        "workflow_type": "procurement_justification",
        "status": "COMPLETED",
        "current_node": "document_generation",
        "step_count": 3,
        "agent_outputs": {"document_generation": {"recommendation": "Approve Vendor A"}},
        "created_at": "2026-12-03T00:00:00Z",
        "updated_at": "2026-12-03T00:01:00Z",
    }
    adapted = adapt_team_b_workflow(raw)
    assert adapted["id"] == "wf-team-b-01"
    assert adapted["status"] == "completed"
    assert adapted["output"] == {"document_generation": {"recommendation": "Approve Vendor A"}}
    assert adapted["input_parameters"]["current_node"] == "document_generation"
    assert adapted["input_parameters"]["step_count"] == 3


def test_team_b_event_adapter_normalizes_completed_bottleneck_and_snapshot():
    # workflow_completed with output_document -> final_output
    ev_completed = adapt_team_b_event(
        {
            "event_id": "ev-1",
            "event_type": "workflow_completed",
            "workflow_id": "wf-1",
            "payload": {
                "from_node": "document_generation",
                "output_document": {"recommendation": "Approve Vendor A"},
            },
        },
        "wf-1",
    )
    assert ev_completed is not None
    assert ev_completed["payload"]["final_output"] == {"recommendation": "Approve Vendor A"}

    # agent_completed without summary/output_summary -> synthesized summary
    ev_agent = adapt_team_b_event(
        {
            "event_id": "ev-2",
            "event_type": "agent_completed",
            "workflow_id": "wf-1",
            "payload": {
                "agent_role": "compliance",
                "node": "compliance",
                "status": "completed",
                "iterations": 2,
            },
        },
        "wf-1",
    )
    assert ev_agent is not None
    assert ev_agent["agent_role"] == "compliance"
    assert "compliance" in ev_agent["payload"]["output_summary"]
    assert ev_agent["payload"]["iterations_total"] == 2

    # agent_completed with explicit output_summary: None or "" -> synthesized fallback
    ev_agent_none = adapt_team_b_event(
        {
            "event_id": "ev-2b",
            "event_type": "agent_completed",
            "workflow_id": "wf-1",
            "agent_role": "research",
            "payload": {"node": "research", "output_summary": None},
        },
        "wf-1",
    )
    assert ev_agent_none is not None
    assert isinstance(ev_agent_none["payload"]["output_summary"], str)
    assert len(ev_agent_none["payload"]["output_summary"]) > 0

    ev_agent_empty = adapt_team_b_event(
        {
            "event_id": "ev-2c",
            "event_type": "agent_completed",
            "workflow_id": "wf-1",
            "agent_role": "analysis",
            "payload": {"node": "analysis", "output_summary": ""},
        },
        "wf-1",
    )
    assert ev_agent_empty is not None
    assert "analysis" in ev_agent_empty["payload"]["output_summary"]

    # bottleneck_detected -> state_transitioned
    ev_bottleneck = adapt_team_b_event(
        {
            "event_id": "ev-3",
            "event_type": "bottleneck_detected",
            "workflow_id": "wf-1",
            "payload": {"node": "research", "reason": "Slow query"},
        },
        "wf-1",
    )
    assert ev_bottleneck is not None
    assert ev_bottleneck["event_type"] == "state_transitioned"
    assert ev_bottleneck["payload"]["from_state"] == "research"
    assert ev_bottleneck["payload"]["to_state"] == "bottleneck_flagged"
    assert ev_bottleneck["payload"]["bottleneck"] is True

    # Snapshot without event_type
    snap = adapt_team_b_event(
        {
            "workflow_id": "wf-1",
            "status": "running",
            "current_node": "analysis",
            "step_count": 2,
        },
        "wf-1",
    )
    assert snap is not None
    assert snap["event_type"] == "agent_started"
    assert snap["agent_role"] == "analysis"


def test_ws_replay_deduplicates_events_via_send_once(
    client: TestClient, operator_headers: dict, viewer_tokens: dict
):
    created = client.post(
        "/api/v1/workflows",
        json={"workflow_type": "vendor_onboarding", "input_parameters": {"vendor_name": "Acme"}},
        headers=operator_headers,
    )
    assert created.status_code == 201
    wf_id = created.json()["id"]

    # Seed two deterministic events in simulation_engine
    ev1 = AgentEvent(
        event_id="evt-dedup-1",
        event_type="agent_started",
        workflow_id=wf_id,
        agent_role="document_verification",
        timestamp="2026-12-03T08:00:00Z",
        payload={"agent_id": "agent-docverify-01", "iteration": 1},
    )
    ev2 = AgentEvent(
        event_id="evt-dedup-2",
        event_type="agent_completed",
        workflow_id=wf_id,
        agent_role="document_verification",
        timestamp="2026-12-03T08:00:05Z",
        payload={"agent_id": "agent-docverify-01", "output_summary": "Verified", "iterations_total": 1},
    )
    simulation_engine.events[wf_id] = [ev1, ev2]

    with client.websocket_connect(
        f"/api/v1/workflows/{wf_id}/events?token={viewer_tokens['access_token']}"
    ) as ws:
        first = json.loads(ws.receive_text())
        second = json.loads(ws.receive_text())
        assert {first["event_id"], second["event_id"]} == {"evt-dedup-1", "evt-dedup-2"}

        # Asking to replay from evt-dedup-1 must NOT re-send evt-dedup-2 because send_once already sent it
        ws.send_text(json.dumps({"last_event_id": "evt-dedup-1"}))
        # Seed a third event and request replay from evt-dedup-1 -> only evt-dedup-3 arrives
        ev3 = AgentEvent(
            event_id="evt-dedup-3",
            event_type="workflow_completed",
            workflow_id=wf_id,
            agent_role="Orchestrator",
            timestamp="2026-12-03T08:00:10Z",
            payload={"final_output": {"status": "ok"}},
        )
        simulation_engine.events[wf_id].append(ev3)
        ws.send_text(json.dumps({"last_event_id": "evt-dedup-1"}))
        third = json.loads(ws.receive_text())
        assert third["event_id"] == "evt-dedup-3"


def test_workflow_resume_and_restart_endpoints(
    client: TestClient, operator_headers: dict
):
    created = client.post(
        "/api/v1/workflows",
        json={"workflow_type": "invoice_verification", "input_parameters": {"invoice_number": "INV-1"}},
        headers=operator_headers,
    )
    assert created.status_code == 201
    wf_id = created.json()["id"]

    # Cannot resume a running workflow
    conflict = client.post(f"/api/v1/workflows/{wf_id}/resume", headers=operator_headers)
    assert conflict.status_code == 409

    # Cancel workflow then resume it
    cancelled = client.post(f"/api/v1/workflows/{wf_id}/cancel", headers=operator_headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    resumed = client.post(f"/api/v1/workflows/{wf_id}/resume", headers=operator_headers)
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "running"

    # Restart creates a new workflow instance with same inputs
    restarted = client.post(f"/api/v1/workflows/{wf_id}/restart", headers=operator_headers)
    assert restarted.status_code == 201
    assert restarted.json()["id"] != wf_id
    assert restarted.json()["workflow_type"] == "invoice_verification"


def test_search_rejects_blank_query_and_returns_503_when_unconfigured(
    client: TestClient, viewer_headers: dict, monkeypatch: pytest.MonkeyPatch
):
    blank = client.post(
        "/api/v1/search",
        json={"query": "   \t\n  ", "top_k": 5},
        headers=viewer_headers,
    )
    assert blank.status_code == 422

    monkeypatch.setattr(settings, "SEARCH_API_URL", "")
    monkeypatch.setattr(settings, "TEAM_A_API_KEY", "")
    unconfigured = client.post(
        "/api/v1/search",
        json={"query": "approved sandalwood vendors", "top_k": 5},
        headers=viewer_headers,
    )
    assert unconfigured.status_code == 503


def test_search_rejects_invalid_filters_with_422(
    client: TestClient, viewer_headers: dict
):
    bad_source = client.post(
        "/api/v1/search",
        json={"query": "vendor policy", "filters": {"source_type": "pdf"}},
        headers=viewer_headers,
    )
    assert bad_source.status_code == 422

    bad_modality = client.post(
        "/api/v1/search",
        json={"query": "vendor policy", "filters": {"modality": "table"}},
        headers=viewer_headers,
    )
    assert bad_modality.status_code == 422

    unknown_filter = client.post(
        "/api/v1/search",
        json={"query": "vendor policy", "filters": {"unknown_key": "abc"}},
        headers=viewer_headers,
    )
    assert unknown_filter.status_code == 422

    valid_filters = client.post(
        "/api/v1/search",
        json={
            "query": "vendor policy",
            "filters": {"source_type": "wiki", "modality": "image_derived"},
        },
        headers=viewer_headers,
    )
    # Passes 422 validation (returns 503 only because Team 1a isn't configured in unit test)
    assert valid_filters.status_code == 503


def test_mock_ws_replay_deduplicates_events_via_send_once(
    client: TestClient, operator_headers: dict, viewer_tokens: dict
):
    created = client.post(
        "/mock/workflows",
        json={"workflow_type": "vendor_onboarding", "auto_simulate": False},
        headers=operator_headers,
    )
    assert created.status_code == 201
    wf_id = created.json()["id"]

    ev1 = AgentEvent(
        event_id="mock-evt-1",
        event_type="agent_started",
        workflow_id=wf_id,
        agent_role="compliance",
        timestamp="2026-12-03T08:00:00Z",
        payload={"agent_id": "agent-compliance-01", "iteration": 1},
    )
    ev2 = AgentEvent(
        event_id="mock-evt-2",
        event_type="agent_completed",
        workflow_id=wf_id,
        agent_role="compliance",
        timestamp="2026-12-03T08:00:05Z",
        payload={"agent_id": "agent-compliance-01", "output_summary": "Compliant", "iterations_total": 1},
    )
    simulation_engine.events[wf_id] = [ev1, ev2]

    with client.websocket_connect(
        f"/mock/workflows/{wf_id}/events?token={viewer_tokens['access_token']}"
    ) as ws:
        r1 = json.loads(ws.receive_text())
        r2 = json.loads(ws.receive_text())
        assert [r1["event_id"], r2["event_id"]] == ["mock-evt-1", "mock-evt-2"]

        # Replaying from mock-evt-1 must NOT re-emit mock-evt-2
        ws.send_text(json.dumps({"last_event_id": "mock-evt-1"}))
        ev3 = AgentEvent(
            event_id="mock-evt-3",
            event_type="workflow_completed",
            workflow_id=wf_id,
            agent_role="Orchestrator",
            timestamp="2026-12-03T08:00:10Z",
            payload={"final_output": {"status": "ok"}},
        )
        simulation_engine.events[wf_id].append(ev3)
        ws.send_text(json.dumps({"last_event_id": "mock-evt-1"}))
        r3 = json.loads(ws.receive_text())
        assert r3["event_id"] == "mock-evt-3"

    # Connecting with query param ?last_event_id=mock-evt-1 skips mock-evt-1
    with client.websocket_connect(
        f"/mock/workflows/{wf_id}/events?token={viewer_tokens['access_token']}&last_event_id=mock-evt-1"
    ) as ws2:
        q1 = json.loads(ws2.receive_text())
        q2 = json.loads(ws2.receive_text())
        assert [q1["event_id"], q2["event_id"]] == ["mock-evt-2", "mock-evt-3"]


def test_live_resume_enforces_trigger_all_permission(
    client: TestClient, operator_headers: dict, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings, "USE_LIVE_TEAM_B", True)
    monkeypatch.setattr(settings, "TEAM_B_URL", "http://team1b.local:8000")
    monkeypatch.setattr(settings, "TEAM_B_API_KEY", "test-key")

    async def fake_snapshot(workflow_id: str):
        return {"workflow_id": workflow_id, "workflow_type": "prompt_regression_test", "status": "failed"}

    monkeypatch.setattr(workflows_api, "_fetch_live_workflow_snapshot", fake_snapshot)
    resp = client.post("/api/v1/workflows/wf-live-prt/resume", headers=operator_headers)
    assert resp.status_code == 403
    assert "workflows:trigger_all" in resp.json()["detail"]


def test_team_b_event_adapter_synthesizes_whitespace_output_summary():
    ev = adapt_team_b_event(
        {
            "event_id": "ev-ws-summary",
            "event_type": "agent_completed",
            "workflow_id": "wf-ws-1",
            "agent_role": "analysis",
            "payload": {"node": "analysis", "output_summary": "   \t  "},
        },
        "wf-ws-1",
    )
    assert ev is not None
    summary = ev["payload"]["output_summary"]
    assert summary.strip() != ""
    assert "analysis" in summary


def test_simulation_engine_get_events_since_handles_snapshot_and_copies():
    wf_id = "wf-snap-copy-test"
    ev1 = AgentEvent(
        event_id="evt-1",
        event_type="agent_started",
        workflow_id=wf_id,
        agent_role="research",
        timestamp="2026-12-08T00:00:00Z",
        payload={"agent_id": "agent-research"},
    )
    ev2 = AgentEvent(
        event_id="evt-2",
        event_type="agent_completed",
        workflow_id=wf_id,
        agent_role="research",
        timestamp="2026-12-08T00:00:05Z",
        payload={"agent_id": "agent-research", "output_summary": "Done"},
    )
    simulation_engine.events[wf_id] = [ev1, ev2]
    try:
        all_from_none = simulation_engine.get_events_since(wf_id, None)
        assert [e.event_id for e in all_from_none] == ["evt-1", "evt-2"]
        all_from_none.clear()
        assert len(simulation_engine.events[wf_id]) == 2

        from_snap = simulation_engine.get_events_since(wf_id, "evt-snap-123")
        assert [e.event_id for e in from_snap] == ["evt-1", "evt-2"]

        from_unknown = simulation_engine.get_events_since(wf_id, "evt-does-not-exist")
        assert [e.event_id for e in from_unknown] == ["evt-1", "evt-2"]

        from_ev1 = simulation_engine.get_events_since(wf_id, "evt-1")
        assert [e.event_id for e in from_ev1] == ["evt-2"]
    finally:
        simulation_engine.events.pop(wf_id, None)


@pytest.mark.parametrize("ws_prefix", ["/mock/workflows", "/api/v1/workflows"])
def test_ws_live_broadcast_plus_inband_replay_zero_duplicates(
    client: TestClient,
    operator_headers: dict,
    viewer_tokens: dict,
    ws_prefix: str,
):
    created = client.post(
        "/mock/workflows",
        json={"workflow_type": "vendor_onboarding", "auto_simulate": False},
        headers=operator_headers,
    )
    assert created.status_code == 201
    wf_id = created.json()["id"]

    ev1 = AgentEvent(
        event_id="evt-live-1",
        event_type="agent_started",
        workflow_id=wf_id,
        agent_role="compliance",
        timestamp="2026-12-08T00:00:00Z",
        payload={"agent_id": "agent-compliance", "iteration": 1},
    )
    ev2 = AgentEvent(
        event_id="evt-live-2",
        event_type="agent_completed",
        workflow_id=wf_id,
        agent_role="compliance",
        timestamp="2026-12-08T00:00:02Z",
        payload={"agent_id": "agent-compliance", "output_summary": "Done", "iterations_total": 1},
    )
    ev3 = AgentEvent(
        event_id="evt-live-3",
        event_type="workflow_completed",
        workflow_id=wf_id,
        agent_role="Orchestrator",
        timestamp="2026-12-08T00:00:04Z",
        payload={"final_output": {"status": "ok"}},
    )
    simulation_engine.events[wf_id] = [ev1]

    received_ids = []
    with client.websocket_connect(
        f"{ws_prefix}/{wf_id}/events?token={viewer_tokens['access_token']}"
    ) as ws:
        received_ids.append(json.loads(ws.receive_text())["event_id"])
        assert received_ids == ["evt-live-1"]

        # Live broadcast ev2 through registered send_once callback
        client.portal.call(simulation_engine.broadcast_event, wf_id, ev2)
        received_ids.append(json.loads(ws.receive_text())["event_id"])
        assert received_ids == ["evt-live-1", "evt-live-2"]

        # In-band replay from evt-live-1 must NOT re-emit evt-live-2
        ws.send_text(json.dumps({"last_event_id": "evt-live-1"}))

        # Subsequent live broadcast ev3 arrives cleanly with no duplicate ev2 before it
        client.portal.call(simulation_engine.broadcast_event, wf_id, ev3)
        received_ids.append(json.loads(ws.receive_text())["event_id"])

    assert received_ids == ["evt-live-1", "evt-live-2", "evt-live-3"]
    assert len(received_ids) == len(set(received_ids))

    # Reconnecting with synthetic snapshot ID returns full history instead of dropping events
    with client.websocket_connect(
        f"{ws_prefix}/{wf_id}/events?token={viewer_tokens['access_token']}&last_event_id=evt-snap-123"
    ) as ws_snap:
        reconnected_ids = [json.loads(ws_snap.receive_text())["event_id"] for _ in range(3)]
    assert reconnected_ids == ["evt-live-1", "evt-live-2", "evt-live-3"]


@pytest.mark.parametrize("snapshot_value", [None, {"workflow_id": "wf-live-1", "status": "failed"}])
def test_live_resume_and_restart_fail_closed_when_snapshot_unavailable(
    client: TestClient,
    operator_headers: dict,
    admin_headers: dict,
    monkeypatch: pytest.MonkeyPatch,
    snapshot_value,
):
    monkeypatch.setattr(settings, "USE_LIVE_TEAM_B", True)
    monkeypatch.setattr(settings, "TEAM_B_URL", "http://team1b.local:8000")
    monkeypatch.setattr(settings, "TEAM_B_API_KEY", "test-key")

    async def fake_snapshot(workflow_id: str):
        return snapshot_value

    upstream_post_calls = []

    async def fake_post(self, url, *args, **kwargs):
        upstream_post_calls.append(str(url))
        return httpx.Response(
            status_code=200,
            json={
                "workflow_id": "wf-live-1",
                "workflow_type": "procurement_justification",
                "status": "running",
            },
            request=httpx.Request("POST", str(url)),
        )

    monkeypatch.setattr(workflows_api, "_fetch_live_workflow_snapshot", fake_snapshot)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    # Operator lacks workflows:trigger_all -> must fail closed with 502 and zero upstream POST calls
    op_resume = client.post("/api/v1/workflows/wf-live-1/resume", headers=operator_headers)
    assert op_resume.status_code == 502
    assert "Unable to verify workflow type and permissions" in op_resume.json()["detail"]

    op_restart = client.post("/api/v1/workflows/wf-live-1/restart", headers=operator_headers)
    assert op_restart.status_code == 502
    assert "Unable to verify workflow type and permissions" in op_restart.json()["detail"]
    assert upstream_post_calls == []

    # Admin holds workflows:trigger_all -> succeeds even when snapshot is unavailable
    admin_resume = client.post("/api/v1/workflows/wf-live-1/resume", headers=admin_headers)
    assert admin_resume.status_code == 200
    assert admin_resume.json()["status"] == "running"

    admin_restart = client.post("/api/v1/workflows/wf-live-1/restart", headers=admin_headers)
    assert admin_restart.status_code == 201
    assert admin_restart.json()["status"] == "running"
    assert upstream_post_calls == [
        "http://team1b.local:8000/workflows/wf-live-1/resume",
        "http://team1b.local:8000/workflows/wf-live-1/restart",
    ]
