from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from backend.app.api.v1.auth import reset_auth_rate_limiter
from backend.app.core.config import settings
from backend.app.core.security import decode_access_token, hash_token
from backend.app.models.auth import RefreshToken, User


def test_login_issues_jwt_and_refresh_with_15m_cap(client: TestClient):
    resp = client.post(
        "/api/v1/auth/token",
        json={"username": "admin", "password": settings.DEV_ADMIN_PASSWORD or "AdminPass123!", "grant_type": "password"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert 1 <= data["expires_in"] <= 900

    claims = decode_access_token(data["access_token"])
    assert claims is not None
    assert claims["role"] == "administrator"
    assert "workflows:trigger_all" in claims["permissions"]
    assert "sub" in claims and "exp" in claims and "iat" in claims


def test_login_invalid_credentials_returns_401(client: TestClient):
    resp = client.post(
        "/api/v1/auth/token",
        json={"username": "admin", "password": "wrong-password", "grant_type": "password"},
    )
    assert resp.status_code == 401


def test_refresh_token_rotation_and_logout_revocation(client: TestClient, admin_tokens: dict):
    old_refresh = admin_tokens["refresh_token"]
    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh, "grant_type": "refresh_token"},
    )
    assert refresh_resp.status_code == 200
    rotated = refresh_resp.json()
    assert rotated["refresh_token"] != old_refresh

    # Re-using the rotated-out refresh token must fail
    reuse_resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh, "grant_type": "refresh_token"},
    )
    assert reuse_resp.status_code == 401

    # Logout revokes the active refresh token
    logout_resp = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": rotated["refresh_token"]},
        headers={"Authorization": f"Bearer {rotated['access_token']}"},
    )
    assert logout_resp.status_code == 200

    post_logout_refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": rotated["refresh_token"], "grant_type": "refresh_token"},
    )
    assert post_logout_refresh.status_code == 401


def test_refresh_handles_non_utc_aware_expires_at(client: TestClient, db_session: Session):
    user = db_session.query(User).filter(User.username == "operator").first()
    assert user is not None
    raw_token = "non-utc-aware-refresh-token"
    plus_five_tz = timezone(timedelta(hours=5, minutes=30))
    # 10 minutes from now in +05:30 -> still valid in UTC, would fail naive .replace(utc) if < now+5h30m
    expires_plus_five = datetime.now(plus_five_tz) + timedelta(minutes=10)
    db_session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=expires_plus_five,
            revoked=False,
        )
    )
    db_session.commit()

    resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": raw_token, "grant_type": "refresh_token"},
    )
    assert resp.status_code == 200


def test_auth_token_sliding_window_rate_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_WINDOW_SECONDS", 60)
    reset_auth_rate_limiter()

    for _ in range(3):
        r = client.post(
            "/api/v1/auth/token",
            json={"username": "admin", "password": "bad", "grant_type": "password"},
        )
        assert r.status_code == 401

    limited = client.post(
        "/api/v1/auth/token",
        json={"username": "admin", "password": "bad", "grant_type": "password"},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_rbac_viewer_operator_admin_and_trigger_all(
    client: TestClient,
    admin_headers: dict,
    operator_headers: dict,
    viewer_headers: dict,
):
    # Viewer blocked from admin & mutations
    assert client.get("/api/v1/admin/users", headers=viewer_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/workflows",
            json={"workflow_type": "procurement_justification", "input_parameters": {}},
            headers=viewer_headers,
        ).status_code
        == 403
    )

    # Operator blocked from admin and prompt_regression_test (requires workflows:trigger_all)
    assert client.get("/api/v1/admin/users", headers=operator_headers).status_code == 403
    op_standard = client.post(
        "/api/v1/workflows",
        json={"workflow_type": "procurement_justification", "input_parameters": {"query": "test"}},
        headers=operator_headers,
    )
    assert op_standard.status_code == 201

    op_admin_wf = client.post(
        "/api/v1/workflows",
        json={"workflow_type": "prompt_regression_test", "input_parameters": {"prompt_suite": "s1"}},
        headers=operator_headers,
    )
    assert op_admin_wf.status_code == 403
    assert "workflows:trigger_all" in op_admin_wf.json()["detail"]

    # Admin can trigger prompt_regression_test and manage users
    admin_wf = client.post(
        "/api/v1/workflows",
        json={"workflow_type": "prompt_regression_test", "input_parameters": {"prompt_suite": "s1"}},
        headers=admin_headers,
    )
    assert admin_wf.status_code == 201
    prt_id = admin_wf.json()["id"]
    assert client.post(f"/api/v1/workflows/{prt_id}/cancel", headers=admin_headers).status_code == 200

    # Operator cannot resume or restart prompt_regression_test (requires workflows:trigger_all)
    op_resume_prt = client.post(f"/api/v1/workflows/{prt_id}/resume", headers=operator_headers)
    assert op_resume_prt.status_code == 403
    assert "workflows:trigger_all" in op_resume_prt.json()["detail"]

    op_restart_prt = client.post(f"/api/v1/workflows/{prt_id}/restart", headers=operator_headers)
    assert op_restart_prt.status_code == 403
    assert "workflows:trigger_all" in op_restart_prt.json()["detail"]

    assert client.get("/api/v1/admin/users", headers=admin_headers).status_code == 200


def test_mock_endpoints_require_auth_and_rbac(
    client: TestClient,
    admin_headers: dict,
    operator_headers: dict,
    viewer_headers: dict,
    viewer_tokens: dict,
):
    # Unauthenticated HTTP mock endpoint rejected
    assert client.get("/mock/workflows").status_code == 401
    assert (
        client.post(
            "/mock/workflows",
            json={"workflow_type": "procurement_justification", "auto_simulate": False},
        ).status_code
        == 401
    )

    # Viewer cannot trigger mock workflow
    assert (
        client.post(
            "/mock/workflows",
            json={"workflow_type": "procurement_justification", "auto_simulate": False},
            headers=viewer_headers,
        ).status_code
        == 403
    )

    # Operator cannot trigger prompt_regression_test on /mock/workflows
    op_mock_prt = client.post(
        "/mock/workflows",
        json={"workflow_type": "prompt_regression_test", "auto_simulate": False},
        headers=operator_headers,
    )
    assert op_mock_prt.status_code == 403
    assert "workflows:trigger_all" in op_mock_prt.json()["detail"]

    # Admin can trigger prompt_regression_test on /mock/workflows
    admin_mock_prt = client.post(
        "/mock/workflows",
        json={"workflow_type": "prompt_regression_test", "auto_simulate": False},
        headers=admin_headers,
    )
    assert admin_mock_prt.status_code == 201

    # Operator can create & viewer can list
    created = client.post(
        "/mock/workflows",
        json={"workflow_type": "procurement_justification", "auto_simulate": False},
        headers=operator_headers,
    )
    assert created.status_code == 201
    wf_id = created.json()["id"]
    assert client.get("/mock/workflows", headers=viewer_headers).status_code == 200

    # Mock WS requires valid JWT
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/mock/workflows/{wf_id}/events"):
            pass

    # Valid JWT on mock WS connects cleanly
    with client.websocket_connect(
        f"/mock/workflows/{wf_id}/events?token={viewer_tokens['access_token']}"
    ) as ws:
        ws.send_text('{"ping": true}')
