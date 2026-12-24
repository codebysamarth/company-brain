from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import app


TEAM_1C_ROOT = Path(__file__).resolve().parents[2]


def test_requirements_include_postgres_driver_and_alembic():
    req_text = (TEAM_1C_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    assert "psycopg2-binary" in req_text
    assert "alembic" in req_text


def test_alembic_offline_postgresql_ddl_covers_all_seven_tables():
    env = dict(os.environ)
    env["DATABASE_URL"] = "postgresql://user:pass@localhost:5432/company_brain"
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head", "--sql"],
        cwd=str(TEAM_1C_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Alembic failed: {proc.stderr}"
    sql_out = proc.stdout
    for table_name in (
        "users",
        "role_permissions",
        "refresh_tokens",
        "risk_registers",
        "vendor_evaluations",
        "audit_checklists",
        "audit_checklist_items",
    ):
        assert f"CREATE TABLE {table_name}" in sql_out
    assert "uq_checklist_item_order" in sql_out


def test_production_settings_guardrails():
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="short",
            DATABASE_URL="postgresql://u:p@db:5432/cb",
            SEARCH_API_URL="https://team1a/api/v1",
            TEAM_A_API_KEY="k",
        )

    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="a" * 40,
            DATABASE_URL="sqlite:///./dev.db",
            SEARCH_API_URL="https://team1a/api/v1",
            TEAM_A_API_KEY="k",
        )

    prod = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="a" * 40,
        DATABASE_URL="postgresql://u:p@db:5432/cb",
        SEARCH_API_URL="https://team1a/api/v1",
        TEAM_A_API_KEY="k",
        USE_LIVE_TEAM_B=True,
        TEAM_B_URL="https://team1b",
        TEAM_B_API_KEY="kb",
    )
    assert prod.SEED_DEMO_USERS is False
    assert prod.ENABLE_MOCK_ENDPOINTS is False
    assert prod.COOKIE_SECURE is True


def test_security_headers_present_on_http_responses(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_openapi_contract_matches_live_app():
    contract = json.loads((TEAM_1C_ROOT / "contracts" / "openapi.json").read_text(encoding="utf-8"))
    live = app.openapi()
    assert set(contract["paths"].keys()) == set(live["paths"].keys())
