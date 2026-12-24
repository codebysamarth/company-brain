"""Scheduled source sync: every manager's connected apps and the .env sources go through the ingestion API; one failing
app never stops the rest."""
from contextlib import contextmanager
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.config.settings import settings
from src.rag.connectors import email_imap, slack, sync
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.db.models import Base, ConnectionRecord
from src.rag.models.schemas import SourceType
from src.rag.services import connection_service

_NO_CREDENTIALS = {"SLACK_BOT_TOKEN": "", "IMAP_HOST": "", "IMAP_USER": "", "IMAP_PASSWORD": ""}


@pytest.fixture(autouse=True)
def db():
    """The sync reads stored tokens and writes the last-sync result: an in-memory database, never the live one."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    @contextmanager
    def scope():
        session = session_factory()
        try:
            yield session
            session.commit()
        finally:
            session.close()

    with patch.object(sync, "session_scope", scope):
        yield session_factory()


def _settings(**values):
    return patch.multiple(settings, **{**_NO_CREDENTIALS, **values})


def _doc(doc_id: str) -> DocumentSubmissionRequest:
    return DocumentSubmissionRequest(source_type=SourceType.MESSAGING, source_document_id=doc_id, content=f"text {doc_id}")


def test_sources_without_credentials_are_skipped():
    with _settings(), patch.object(slack, "fetch_documents") as fetch:
        assert sync.sync("http://api", "k", since_days=7) == {}
    fetch.assert_not_called()


def test_configured_sources_are_submitted_and_a_failing_source_does_not_stop_the_rest():
    seen = []

    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/documents" and request.headers["X-API-Key"] == "k"
        seen.append(request.read())
        return httpx.Response(202 if len(seen) == 1 else 200, json={})

    with _settings(SLACK_BOT_TOKEN="xoxb-test", IMAP_HOST="imap.example", IMAP_USER="u", IMAP_PASSWORD="p"), \
         patch.object(slack, "fetch_documents", return_value=[_doc("C1:1"), _doc("C1:2")]) as fetch_slack, \
         patch.object(email_imap, "fetch_documents", side_effect=OSError("login failed")):
        report = sync.sync("http://api", "k", since_days=7, transport=httpx.MockTransport(api))

    assert report["slack"] == {"queued": 1, "duplicate": 1}
    assert "login failed" in report["email"]["error"]
    assert fetch_slack.call_args.args[2] == 7  # the look-back window reaches the connector


def _connect(db, name: str, provider: str, token: str, **grant) -> str:
    manager = connection_service.create_manager(db, name)
    connection_service.save_token(db, manager.id, provider, token, **grant)
    return manager.id


_API = httpx.MockTransport(lambda r: httpx.Response(202, json={}))


def test_each_managers_app_is_synced_with_their_own_token_and_recorded_on_their_row(db):
    from src.rag.connectors import notion

    asha = _connect(db, "Asha", "notion", "secret_asha", account="Asha's workspace")
    vikram = _connect(db, "Vikram", "notion", "secret_vikram")
    page = DocumentSubmissionRequest(source_type=SourceType.WIKI, source_document_id="p1", content="QC SOP")

    with _settings(), patch.object(notion, "NotionClient") as client,          patch.object(notion, "fetch_documents", return_value=[page]) as fetch:
        report = sync.sync("http://api", "k", since_days=365, transport=_API)

    assert report == {"notion/Asha": {"queued": 1}, "notion/Vikram": {"queued": 1}}
    assert [c.args[0] for c in client.call_args_list] == ["secret_asha", "secret_vikram"]
    assert fetch.call_args.args[1] == 365
    db.expire_all()
    assert db.get(ConnectionRecord, (asha, "notion")).last_sync_result == {"queued": 1}
    assert db.get(ConnectionRecord, (vikram, "notion")).last_sync_at


def test_a_slack_bot_token_shared_by_several_managers_is_read_once(db):
    _connect(db, "Asha", "slack", "xoxb-same")
    _connect(db, "Vikram", "slack", "xoxb-same")
    with _settings(SLACK_BOT_TOKEN="xoxb-same"), patch.object(slack, "SlackClient"),          patch.object(slack, "fetch_documents", return_value=[_doc("C1:1")]) as fetch:
        report = sync.sync("http://api", "k", since_days=7, transport=_API)
    assert fetch.call_count == 1
    assert report == {"slack/Asha": {"queued": 1}, "slack/Vikram": {"queued": 1}, "slack": {"queued": 1}}


def test_a_first_sync_covers_only_the_manager_and_app_just_connected(db):
    from src.rag.connectors import notion

    asha = _connect(db, "Asha", "slack", "xoxb-a")
    connection_service.save_token(db, asha, "notion", "secret_a")
    _connect(db, "Vikram", "slack", "xoxb-v")

    with _settings(SLACK_BOT_TOKEN="xoxb-env"), patch.object(slack, "SlackClient") as client,          patch.object(slack, "fetch_documents", return_value=[]), patch.object(notion, "fetch_documents") as notion_fetch:
        report = sync.sync("http://api", "k", since_days=365, manager_id=asha, providers={"slack"}, transport=_API)

    assert list(report) == ["slack/Asha"] and [c.args[0] for c in client.call_args_list] == ["xoxb-a"]
    notion_fetch.assert_not_called()


def test_an_expired_jira_token_is_refreshed_and_the_rotated_one_stored(db):
    from datetime import datetime, timedelta, timezone

    from src.rag.connectors import jira
    from src.rag.models.documents import OAuthGrant

    asha = _connect(db, "Asha", "jira", "old-access", account="kathica", refresh_token="ref-1",
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=5))
    fresh = OAuthGrant(access_token="new-access", refresh_token="ref-2", expires_at=datetime.now(timezone.utc) + timedelta(hours=1))

    with _settings(JIRA_CLIENT_ID="cid", JIRA_CLIENT_SECRET="cs"),          patch.object(jira, "refresh", return_value=fresh) as refresh, patch.object(jira, "JiraClient") as client,          patch.object(jira, "fetch_documents", return_value=[_doc("KAN-1")]):
        report = sync.sync("http://api", "k", since_days=7, transport=_API)

    assert report == {"jira/Asha": {"queued": 1}}
    assert refresh.call_args.args == ("ref-1", "cid", "cs") and client.call_args.args[0] == "new-access"
    db.expire_all()
    stored = connection_service.grant(db, asha, "jira")
    assert (stored.access_token, stored.refresh_token, stored.account) == ("new-access", "ref-2", "kathica")


def test_one_managers_revoked_install_is_reported_on_their_row_and_the_rest_still_sync(db):
    from datetime import datetime, timedelta, timezone

    from src.rag.connectors import gmail

    asha = _connect(db, "Asha", "gmail", "old", refresh_token="revoked",
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    _connect(db, "Vikram", "gmail", "ya29.valid")

    with _settings(GMAIL_CLIENT_ID="cid", GMAIL_CLIENT_SECRET="cs"),          patch.object(gmail, "refresh", side_effect=gmail.GmailError("oauth2/token: invalid_grant")),          patch.object(gmail, "GmailClient"), patch.object(gmail, "fetch_documents", return_value=[_doc("m1")]):
        report = sync.sync("http://api", "k", since_days=7, transport=_API)

    assert "invalid_grant" in report["gmail/Asha"]["error"] and report["gmail/Vikram"] == {"queued": 1}
    db.expire_all()
    assert "invalid_grant" in db.get(ConnectionRecord, (asha, "gmail")).last_sync_result["error"]


def test_a_removed_manager_is_no_longer_synced(db):
    asha = _connect(db, "Asha", "slack", "xoxb-a")
    connection_service.delete_manager(db, asha)
    with _settings(), patch.object(slack, "fetch_documents") as fetch:
        assert sync.sync("http://api", "k", since_days=7, transport=_API) == {}
    fetch.assert_not_called()
