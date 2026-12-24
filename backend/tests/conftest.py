from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

TEAM_1C_ROOT = Path(__file__).resolve().parents[2]
if str(TEAM_1C_ROOT) not in sys.path:
    sys.path.insert(0, str(TEAM_1C_ROOT))

os.environ.setdefault("ENVIRONMENT", "test")

from backend.app.api.v1.auth import reset_auth_rate_limiter
from backend.app.api.v1.workflows import _live_event_history
from backend.app.core.config import settings
from backend.app.db import seed as seed_module
from backend.app.db import session as session_module
from backend.app.db.base import Base
from backend.app.db.seed import init_db
from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.mocks.simulation_engine import simulation_engine


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    orig_engine = session_module.engine
    orig_session_local = session_module.SessionLocal
    orig_seed_engine = seed_module.engine
    orig_seed_session_local = seed_module.SessionLocal

    session_module.engine = test_engine
    session_module.SessionLocal = TestingSessionLocal
    seed_module.engine = test_engine
    seed_module.SessionLocal = TestingSessionLocal

    Base.metadata.create_all(bind=test_engine)
    db = TestingSessionLocal()
    try:
        init_db(db=db, include_demo_users=True)
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()
        session_module.engine = orig_engine
        session_module.SessionLocal = orig_session_local
        seed_module.engine = orig_seed_engine
        seed_module.SessionLocal = orig_seed_session_local


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    reset_auth_rate_limiter()
    _live_event_history.clear()
    simulation_engine.workflows.clear()
    simulation_engine.events.clear()
    simulation_engine.active_connections.clear()

    with TestClient(app) as test_client:
        yield test_client

    for task in list(simulation_engine.running_tasks.values()):
        if not task.done():
            task.cancel()
    simulation_engine.running_tasks.clear()
    app.dependency_overrides.clear()
    reset_auth_rate_limiter()


def login_as(client: TestClient, username: str, password: str) -> dict:
    resp = client.post(
        "/api/v1/auth/token",
        json={"username": username, "password": password, "grant_type": "password"},
    )
    assert resp.status_code == 200, f"Login failed for {username}: {resp.text}"
    return resp.json()


@pytest.fixture
def admin_tokens(client: TestClient) -> dict:
    return login_as(client, "admin", settings.DEV_ADMIN_PASSWORD or "AdminPass123!")


@pytest.fixture
def operator_tokens(client: TestClient) -> dict:
    return login_as(client, "operator", settings.DEV_OPERATOR_PASSWORD or "OperatorPass123!")


@pytest.fixture
def viewer_tokens(client: TestClient) -> dict:
    return login_as(client, "viewer", settings.DEV_VIEWER_PASSWORD or "ViewerPass123!")


@pytest.fixture
def admin_headers(admin_tokens: dict) -> dict:
    return {"Authorization": f"Bearer {admin_tokens['access_token']}"}


@pytest.fixture
def operator_headers(operator_tokens: dict) -> dict:
    return {"Authorization": f"Bearer {operator_tokens['access_token']}"}


@pytest.fixture
def viewer_headers(viewer_tokens: dict) -> dict:
    return {"Authorization": f"Bearer {viewer_tokens['access_token']}"}
