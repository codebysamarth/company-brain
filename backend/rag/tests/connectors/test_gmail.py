"""Gmail connector against a fake of Google's real APIs: OAuth (offline access), Gmail profile, messages.list and
messages.get?format=raw. Messages go through the same RFC 822 parser as IMAP, so the email document shape is kept."""
import base64
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from src.rag.connectors import email_imap, gmail


def _raw(subject: str, body: str, msg_id: str) -> str:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, "Riya Shah <riya@kathica.in>", "ops@kathica.in"
    msg["Date"], msg["Message-ID"] = "Wed, 29 Oct 2026 10:00:00 +0530", f"<{msg_id}@kathica.in>"
    msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")  # Gmail sends unpadded base64url


MESSAGES = {
    "m1": _raw("Batch KB-2610-07 quarantined", "pH 10.4 on both meters. Do not ship.", "m1"),
    "m2": _raw("Courier pickup moved", "Pickup is at 4 pm from Friday.", "m2"),
    "m3": _raw("Weekly numbers", "Sales up 12 percent.", "m3"),
}


def _google(calls: list[str], list_status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.host}{request.url.path}")
        if request.url.host == "oauth2.googleapis.com":
            form = {k: v[0] for k, v in parse_qs(request.read().decode()).items()}
            assert (form["client_id"], form["client_secret"]) == ("cid", "csecret")
            if form["grant_type"] == "authorization_code":
                assert (form["code"], form["redirect_uri"]) == ("c0de", "http://cb")
                return httpx.Response(200, json={"access_token": "ya29.a", "refresh_token": "1//r", "expires_in": 3599})
            assert form == {"grant_type": "refresh_token", "client_id": "cid", "client_secret": "csecret", "refresh_token": "1//r"}
            return httpx.Response(200, json={"access_token": "ya29.b", "expires_in": 3599})  # Google keeps the refresh token
        assert request.headers["Authorization"].startswith("Bearer ya29.")
        path = request.url.path
        if path == "/gmail/v1/users/me/profile":
            return httpx.Response(200, json={"emailAddress": "ops@kathica.in"})
        if path == "/gmail/v1/users/me/messages":
            if list_status != 200:
                return httpx.Response(list_status, json={"error": {"code": list_status, "message": "Invalid Credentials"}})
            assert request.url.params["q"] == "newer_than:30d"
            if request.url.params.get("pageToken") == "p2":
                return httpx.Response(200, json={"messages": [{"id": "m3"}]})
            return httpx.Response(200, json={"messages": [{"id": "m1"}, {"id": "m2"}], "nextPageToken": "p2"})
        msg_id = path.rsplit("/", 1)[-1]
        assert request.url.params["format"] == "raw"
        return httpx.Response(200, json={"id": msg_id, "raw": MESSAGES[msg_id]})
    return handler


def _client(handler) -> gmail.GmailClient:
    return gmail.GmailClient("ya29.a", transport=httpx.MockTransport(handler))


def test_authorize_url_asks_for_read_only_mail_and_offline_access():
    url = urlparse(gmail.authorize_url("cid", "http://localhost:8000/connect/gmail/callback", "st8"))
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert (url.netloc, url.path) == ("accounts.google.com", "/o/oauth2/v2/auth")
    assert q["scope"] == "https://www.googleapis.com/auth/gmail.readonly"  # read-only: the sync never sends or deletes
    assert (q["access_type"], q["prompt"], q["response_type"], q["state"]) == ("offline", "consent", "code", "st8")


def test_code_exchange_returns_a_refreshable_grant_named_after_the_mailbox():
    grant = gmail.exchange_code("c0de", "http://cb", "cid", "csecret", transport=httpx.MockTransport(_google([])))
    assert (grant.access_token, grant.refresh_token, grant.account) == ("ya29.a", "1//r", "ops@kathica.in")
    assert grant.expires_at - datetime.now(timezone.utc) > timedelta(minutes=58)


def test_refresh_keeps_the_refresh_token_google_does_not_resend():
    grant = gmail.refresh("1//r", "cid", "csecret", transport=httpx.MockTransport(_google([])))
    assert (grant.access_token, grant.refresh_token) == ("ya29.b", "1//r")


def test_messages_become_email_documents_with_the_imap_shape():
    docs = gmail.fetch_documents(_client(_google([])), since_days=30)

    assert [d.source_document_id for d in docs] == ["m1@kathica.in", "m2@kathica.in", "m3@kathica.in"]
    expected = email_imap.message_to_document(base64.urlsafe_b64decode(MESSAGES["m1"] + "=="))
    assert docs[0] == expected  # one parser for both paths: same title, author, timestamp, metadata
    assert docs[0].title == "Batch KB-2610-07 quarantined" and docs[0].author == "riya@kathica.in"


def test_a_sync_reads_at_most_max_messages():
    calls: list[str] = []
    docs = gmail.fetch_documents(_client(_google(calls)), since_days=30, max_messages=2)
    assert len(docs) == 2 and sum("/messages/m" in c for c in calls) == 2


def test_a_revoked_token_fails_loudly_and_rate_limits_are_retried(monkeypatch):
    with pytest.raises(gmail.GmailError, match="Invalid Credentials"):
        gmail.fetch_documents(_client(_google([], list_status=401)), since_days=30)

    monkeypatch.setattr("time.sleep", lambda s: None)
    real = _google([])
    failures = iter([httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(503)])
    assert len(gmail.fetch_documents(_client(lambda r: next(failures, None) or real(r)), since_days=30)) == 3
