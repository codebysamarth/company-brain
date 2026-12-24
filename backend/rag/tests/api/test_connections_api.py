"""Manager onboarding: one link per manager, a four-app checklist, an OAuth install per app stored on that manager."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.api import public_app
from src.rag.api.app import app
from src.rag.config.settings import settings
from src.rag.db.models import Base, ConnectionRecord, utc_now
from src.rag.db.session import get_db
from src.rag.models.documents import OAuthGrant
from src.rag.services import connection_service

HEADERS = {"X-API-Key": settings.API_KEYS[0]}
BASE = "https://onboard.example.com"
APPS = {"PUBLIC_BASE_URL": BASE, "SLACK_CLIENT_ID": "123.456", "SLACK_CLIENT_SECRET": "shh",
        "NOTION_CLIENT_ID": "notion-cid", "NOTION_CLIENT_SECRET": "notion-secret",
        "GMAIL_CLIENT_ID": "g-cid", "GMAIL_CLIENT_SECRET": "g-secret", "JIRA_CLIENT_ID": "jira-cid", "JIRA_CLIENT_SECRET": "jira-secret"}
NO_APPS = {k: "" for k in APPS}


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with patch.multiple(settings, **APPS), TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _manager(client, name="Asha Rao", email="asha@company.com") -> dict:
    resp = client.post("/api/v1/managers", json={"name": name, "email": email}, headers=HEADERS)
    assert resp.status_code == 201
    return resp.json()


def _start(client, manager: dict, provider: str) -> str:
    resp = client.get(f"/onboard/{manager['id']}/connect/{provider}", follow_redirects=False)
    assert resp.status_code == 307
    return parse_qs(urlparse(resp.headers["location"]).query)["state"][0]


def _finish(client, provider: str, state: str, grant: OAuthGrant):
    with patch(f"src.rag.api.connect.{provider}.exchange_code", return_value=grant) as exchange, \
         patch("src.rag.api.connect.celery_app.send_task") as send:
        resp = client.get(f"/connect/{provider}/callback", params={"code": "c0de", "state": state}, follow_redirects=False)
    return resp, exchange, send


def test_managers_need_the_api_key(client):
    assert client.post("/api/v1/managers", json={"name": "A"}).status_code == 401
    assert client.get("/api/v1/managers").status_code == 401


def test_a_new_manager_gets_a_secret_link_and_four_open_steps(client):
    m = _manager(client)
    assert m["link"] == f"{BASE}/onboard/{m['id']}" and len(m["id"]) >= 32
    assert [(c["provider"], c["connected"]) for c in m["connections"]] == [
        ("slack", False), ("notion", False), ("gmail", False), ("jira", False)]
    assert [x["id"] for x in client.get("/api/v1/managers", headers=HEADERS).json()] == [m["id"]]


def test_each_manager_has_a_different_link(client):
    assert _manager(client, "A")["id"] != _manager(client, "B")["id"]


@pytest.mark.parametrize("body", [{"name": ""}, {}, {"name": "x" * 256}])
def test_a_manager_needs_a_name(client, body):
    assert client.post("/api/v1/managers", json=body, headers=HEADERS).status_code == 422


def test_the_onboarding_page_lists_the_four_apps_without_an_api_key(client):
    m = _manager(client)
    page = client.get(f"/onboard/{m['id']}")
    assert page.status_code == 200 and "Hi Asha Rao" in page.text and "0 of 4 connected" in page.text
    for provider in ("slack", "notion", "gmail", "jira"):
        assert f"/onboard/{m['id']}/connect/{provider}" in page.text


def test_an_unknown_link_is_404(client):
    assert client.get("/onboard/not-a-manager").status_code == 404
    assert client.get("/onboard/not-a-manager/connect/slack", follow_redirects=False).status_code == 404


def test_connect_sends_the_manager_to_the_apps_consent_page(client, db):
    m = _manager(client)
    expected = {"slack": ("slack.com", "/oauth/v2/authorize"), "notion": ("api.notion.com", "/v1/oauth/authorize"),
                "gmail": ("accounts.google.com", "/o/oauth2/v2/auth"), "jira": ("auth.atlassian.com", "/authorize")}
    for provider, (host, path) in expected.items():
        url = urlparse(client.get(f"/onboard/{m['id']}/connect/{provider}", follow_redirects=False).headers["location"])
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        assert (url.netloc, url.path) == (host, path)
        assert q["redirect_uri"] == f"{BASE}/connect/{provider}/callback"  # one fixed URL per app, from PUBLIC_BASE_URL
        assert q["state"] == db.get(ConnectionRecord, (m["id"], provider)).oauth_state


def test_an_app_the_admin_has_not_set_up_says_so(client):
    m = _manager(client)
    with patch.multiple(settings, SLACK_CLIENT_ID="", SLACK_CLIENT_SECRET=""):
        resp = client.get(f"/onboard/{m['id']}/connect/slack", follow_redirects=False)
    assert resp.status_code == 503 and "Ask your admin" in resp.text


def test_allowing_an_app_stores_the_token_on_that_manager_and_returns_to_their_page(client, db):
    m, other = _manager(client), _manager(client, "Vikram")
    resp, exchange, send = _finish(client, "slack", _start(client, m, "slack"),
                                   OAuthGrant(access_token="xoxb-new", account="My-Company"))

    assert resp.status_code == 303 and resp.headers["location"] == f"/onboard/{m['id']}?connected=slack"
    assert exchange.call_args.args == ("c0de", f"{BASE}/connect/slack/callback", "123.456", "shh")
    row = db.get(ConnectionRecord, (m["id"], "slack"))
    assert (row.access_token, row.account, row.oauth_state) == ("xoxb-new", "My-Company", None)
    assert db.get(ConnectionRecord, (other["id"], "slack")) is None
    # that app's first sync, for this manager only, over its history
    assert send.call_args.args[0] == "src.rag.workers.tasks.sync_sources"
    assert send.call_args.kwargs["kwargs"] == {"since_days": settings.SOURCE_FIRST_SYNC_DAYS, "manager_id": m["id"], "provider": "slack"}

    page = client.get(resp.headers["location"]).text
    assert "Slack is connected." in page and "1 of 4 connected" in page and "Connected as My-Company" in page
    assert "xoxb-new" not in page and "xoxb-new" not in client.get("/api/v1/managers", headers=HEADERS).text


def test_all_four_connected_finishes_the_checklist(client):
    m = _manager(client)
    for provider in ("slack", "notion", "gmail", "jira"):
        resp, _, _ = _finish(client, provider, _start(client, m, provider), OAuthGrant(access_token=f"tok-{provider}"))
        assert resp.status_code == 303
    assert "All four apps are connected" in client.get(f"/onboard/{m['id']}").text
    steps = client.get("/api/v1/managers", headers=HEADERS).json()[0]["connections"]
    assert all(s["connected"] for s in steps)


def test_jira_and_gmail_keep_the_refresh_token_and_expiry(client, db):
    m = _manager(client)
    expires = datetime(2030, 1, 1, tzinfo=timezone.utc)
    _finish(client, "jira", _start(client, m, "jira"),
            OAuthGrant(access_token="atl-access", account="kathica", refresh_token="atl-refresh", expires_at=expires))
    stored = connection_service.grant(db, m["id"], "jira")
    assert (stored.access_token, stored.refresh_token, stored.account, stored.expires_at) == ("atl-access", "atl-refresh", "kathica", expires)


def test_denying_on_the_consent_page_returns_to_the_checklist_with_the_reason(client, db):
    m = _manager(client)
    state = _start(client, m, "notion")
    with patch("src.rag.api.connect.notion.exchange_code") as exchange:
        resp = client.get("/connect/notion/callback", params={"error": "access_denied", "state": state}, follow_redirects=False)
    exchange.assert_not_called()
    assert resp.status_code == 303
    assert "Notion was not connected (access_denied)" in client.get(resp.headers["location"]).text
    assert db.get(ConnectionRecord, (m["id"], "notion")).access_token is None


@pytest.mark.parametrize("params", [{"code": "c", "state": "forged"}, {"error": "access_denied", "state": "x"}, {}])
def test_callback_rejects_forged_or_empty_requests(client, db, params):
    m = _manager(client)
    _start(client, m, "slack")
    with patch("src.rag.api.connect.slack.exchange_code") as exchange:
        resp = client.get("/connect/slack/callback", params=params, follow_redirects=False)
    assert resp.status_code == 400
    exchange.assert_not_called()


def test_state_is_single_use_expires_and_belongs_to_one_app(client, db):
    m = _manager(client)
    state = _start(client, m, "slack")
    assert _finish(client, "slack", state, OAuthGrant(access_token="t"))[0].status_code == 303
    assert _finish(client, "slack", state, OAuthGrant(access_token="t"))[0].status_code == 400

    stale = _start(client, m, "slack")
    db.get(ConnectionRecord, (m["id"], "slack")).oauth_state_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()
    assert _finish(client, "slack", stale, OAuthGrant(access_token="t"))[0].status_code == 400

    notion_state = _start(client, m, "notion")
    assert _finish(client, "slack", notion_state, OAuthGrant(access_token="t"))[0].status_code == 400


def test_a_failed_code_exchange_returns_to_the_checklist(client, db):
    m = _manager(client)
    state = _start(client, m, "gmail")
    with patch("src.rag.api.connect.gmail.exchange_code", side_effect=RuntimeError("invalid_client")):
        resp = client.get("/connect/gmail/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert resp.status_code == 303 and "failed=gmail" in resp.headers["location"]
    assert db.get(ConnectionRecord, (m["id"], "gmail")).access_token is None


def test_a_broker_outage_does_not_undo_the_connection(client, db):
    from kombu.exceptions import OperationalError

    m = _manager(client)
    state = _start(client, m, "slack")
    with patch("src.rag.api.connect.slack.exchange_code", return_value=OAuthGrant(access_token="xoxb-1")), \
         patch("src.rag.api.connect.celery_app.send_task", side_effect=OperationalError("down")):
        resp = client.get("/connect/slack/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert resp.status_code == 303 and db.get(ConnectionRecord, (m["id"], "slack")).access_token == "xoxb-1"


def test_removing_a_manager_kills_the_link_and_deletes_the_tokens(client, db):
    m = _manager(client)
    _finish(client, "slack", _start(client, m, "slack"), OAuthGrant(access_token="xoxb-1"))
    assert client.delete(f"/api/v1/managers/{m['id']}", headers=HEADERS).status_code == 204
    assert client.get(f"/onboard/{m['id']}").status_code == 404
    db.expire_all()
    assert db.query(ConnectionRecord).count() == 0
    assert client.delete(f"/api/v1/managers/{m['id']}", headers=HEADERS).status_code == 404


@pytest.mark.parametrize("path", ["/connect/slack", "/api/v1/connections", "/connect/confluence/callback"])
def test_the_old_company_wide_routes_and_unknown_apps_are_gone(client, path):
    assert client.get(path, headers=HEADERS, follow_redirects=False).status_code == 404


def test_the_public_app_serves_the_manager_pages_but_not_the_admin_api(db):
    public_app.app.dependency_overrides[get_db] = lambda: db
    with patch.multiple(settings, **APPS), TestClient(public_app.app) as c:
        manager = connection_service.create_manager(db, "Asha")
        assert c.get(f"/onboard/{manager.id}").status_code == 200
        assert c.get(f"/onboard/{manager.id}/connect/slack", follow_redirects=False).status_code == 307
        assert c.get("/connect/slack/callback", params={"code": "c", "state": "forged"}).status_code == 400
        assert c.get("/api/v1/managers", headers=HEADERS).status_code == 404
        assert c.post("/api/v1/managers", json={"name": "x"}, headers=HEADERS).status_code in (404, 405)
    public_app.app.dependency_overrides.clear()


def test_without_public_base_url_links_use_the_address_the_request_came_in_on(client):
    with patch.multiple(settings, PUBLIC_BASE_URL=""):
        m = _manager(client)
        location = client.get(f"/onboard/{m['id']}/connect/notion", follow_redirects=False).headers["location"]
    assert m["link"].startswith("http://testserver/onboard/")
    assert parse_qs(urlparse(location).query)["redirect_uri"][0] == "http://testserver/connect/notion/callback"


def test_an_app_whose_last_sync_failed_asks_the_manager_to_reconnect(client, db):
    m = _manager(client)
    _finish(client, "gmail", _start(client, m, "gmail"), OAuthGrant(access_token="ya29.a", account="asha@company.com"))
    connection_service.record_sync(db, m["id"], "gmail", {"error": "oauth2/token: invalid_grant"})

    page = client.get(f"/onboard/{m['id']}").text
    assert "Reconnect Gmail" in page and "The last sync failed" in page and "0 of 4 connected" in page

    resp, _, _ = _finish(client, "gmail", _start(client, m, "gmail"), OAuthGrant(access_token="ya29.b", account="asha@company.com"))
    page = client.get(resp.headers["location"]).text
    assert "Reconnect Gmail" not in page and "1 of 4 connected" in page  # a new install forgets the old failure


def test_a_token_refresh_keeps_the_last_sync_result(db):
    manager = connection_service.create_manager(db, "Asha")
    connection_service.save_token(db, manager.id, "jira", "a1", account="site", refresh_token="r1")
    connection_service.record_sync(db, manager.id, "jira", {"queued": 2})
    connection_service.save_token(db, manager.id, "jira", "a2", refresh_token="r2")
    assert db.get(ConnectionRecord, (manager.id, "jira")).last_sync_result == {"queued": 2}


def test_the_first_sync_is_queued_without_waiting_on_the_result_store(client):
    """With Redis down, send_task's result-store subscription hung the callback ~60 s and answered 500 (found by
    scripts/managers_e2e.py); only the publish may touch the broker, and its failure is the OperationalError handled above."""
    m = _manager(client)
    _, _, send = _finish(client, "slack", _start(client, m, "slack"), OAuthGrant(access_token="t"))
    assert send.call_args.kwargs["ignore_result"] is True
