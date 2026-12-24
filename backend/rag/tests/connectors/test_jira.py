"""Jira Cloud connector against a fake of the real Atlassian APIs: OAuth 2.0 (3LO) with rotating refresh tokens,
accessible-resources, enhanced JQL search, Atlassian Document Format bodies."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from src.rag.connectors import jira
from src.rag.services.extraction import SourceExtractor

SITE = {"id": "cloud-1", "name": "kathica", "url": "https://kathica.atlassian.net", "scopes": ["read:jira-work"]}


def _adf(*paragraphs: str) -> dict:
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragraphs]}


def _issue(key: str, summary: str, description: dict | None, comments: list[tuple[str, str]], **fields) -> dict:
    return {"key": key, "fields": {
        "summary": summary, "description": description,
        "status": {"name": "In Progress"}, "priority": {"name": "High"}, "issuetype": {"name": "Bug"},
        "reporter": {"displayName": "Riya Shah"}, "assignee": {"displayName": "Dev Patel"}, "labels": ["qc", "batch"],
        "created": "2026-10-28T09:15:00.000+0530", "updated": "2026-10-30T11:00:00.000+0530",
        "comment": {"comments": [{"author": {"displayName": who}, "created": "2026-10-29T10:00:00.000+0530", "body": _adf(text)}
                                 for who, text in comments]},
        **fields}}


ISSUES = [
    _issue("KAN-12", "Batch KB-2610-07 failed pH check", {"type": "doc", "content": [
        {"type": "heading", "content": [{"type": "text", "text": "What happened"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "pH read "}, {"type": "text", "text": "10.4", "marks": [{"type": "strong"}]},
                                          {"type": "hardBreak"}, {"type": "text", "text": "on the second meter too."}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Quarantine the batch"}]}]}]},
        {"type": "mediaSingle", "content": [{"type": "media", "attrs": {"id": "x"}}]},
    ]}, [("Dev Patel", "Recalibrated, still 10.4."), ("Riya Shah", "Scrap it.")]),
]
PAGE_2 = [_issue("KAN-9", "Label printer jams", None, [])]


def _atlassian(calls: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.host}{request.url.path}")
        if request.url.host == "auth.atlassian.com":
            body = json.loads(request.read())
            assert (body["client_id"], body["client_secret"]) == ("cid", "csecret")
            if body["grant_type"] == "authorization_code":
                assert (body["code"], body["redirect_uri"]) == ("c0de", "http://cb")
                return httpx.Response(200, json={"access_token": "acc-1", "refresh_token": "ref-1", "expires_in": 3600})
            assert body == {"grant_type": "refresh_token", "client_id": "cid", "client_secret": "csecret", "refresh_token": "ref-1"}
            return httpx.Response(200, json={"access_token": "acc-2", "refresh_token": "ref-2", "expires_in": 3600})
        assert request.headers["Authorization"].startswith("Bearer acc-")
        if request.url.path == "/oauth/token/accessible-resources":
            return httpx.Response(200, json=[SITE])
        assert request.url.path == "/ex/jira/cloud-1/rest/api/3/search/jql"
        q = request.url.params
        assert q["jql"] == "updated >= -30d ORDER BY updated DESC"
        assert {"summary", "description", "comment", "status", "priority"} <= set(q["fields"].split(","))
        if q.get("nextPageToken") == "t2":
            return httpx.Response(200, json={"issues": PAGE_2, "isLast": True})
        return httpx.Response(200, json={"issues": ISSUES, "nextPageToken": "t2", "isLast": False})
    return handler


def test_authorize_url_asks_for_read_scopes_and_a_refresh_token():
    url = urlparse(jira.authorize_url("cid", "http://localhost:8000/connect/jira/callback", "st8"))
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert (url.netloc, url.path) == ("auth.atlassian.com", "/authorize")
    assert (q["audience"], q["response_type"], q["prompt"], q["state"], q["client_id"]) == ("api.atlassian.com", "code", "consent", "st8", "cid")
    assert {"read:jira-work", "read:jira-user", "offline_access"} == set(q["scope"].split())


def test_code_exchange_returns_a_grant_with_refresh_token_expiry_and_site():
    grant = jira.exchange_code("c0de", "http://cb", "cid", "csecret", transport=httpx.MockTransport(_atlassian([])))
    assert (grant.access_token, grant.refresh_token, grant.account) == ("acc-1", "ref-1", "kathica")
    assert timedelta(minutes=59) < grant.expires_at - datetime.now(timezone.utc) <= timedelta(hours=1)


def test_refresh_rotates_the_refresh_token():
    grant = jira.refresh("ref-1", "cid", "csecret", transport=httpx.MockTransport(_atlassian([])))
    assert (grant.access_token, grant.refresh_token) == ("acc-2", "ref-2") and grant.expires_at > datetime.now(timezone.utc)


def test_issues_with_comments_become_ticket_documents():
    calls: list[str] = []
    client = jira.JiraClient("acc-1", transport=httpx.MockTransport(_atlassian(calls)))

    docs = jira.fetch_documents(client, since_days=30)

    assert [d.source_document_id for d in docs] == ["KAN-12", "KAN-9"]
    kan = docs[0]
    assert kan.title == "KAN-12: Batch KB-2610-07 failed pH check" and kan.author == "Riya Shah"
    assert kan.content.splitlines() == [
        "What happened",
        "pH read 10.4",
        "on the second meter too.",
        "- Quarantine the batch",
        "",
        "Comments:",
        "[2026-10-29 04:30 UTC] Dev Patel: Recalibrated, still 10.4.",
        "[2026-10-29 04:30 UTC] Riya Shah: Scrap it.",
    ]
    assert kan.timestamp == datetime(2026, 10, 28, 3, 45, tzinfo=timezone.utc)
    assert kan.metadata == {"status": "In Progress", "priority": "High", "issue_type": "Bug", "assignee": "Dev Patel",
                            "tags": ["qc", "batch"], "url": "https://kathica.atlassian.net/browse/KAN-12",
                            "site": "kathica", "updated": "2026-10-30T11:00:00.000+0530"}
    assert docs[1].content == "KAN-9: Label printer jams"  # no description, no comments: the summary still indexes

    text, meta = SourceExtractor.extract(kan.source_type, kan.model_dump(mode="json"))
    assert meta.source_document_id == "KAN-12" and text.startswith("[HIGH] KAN-12")


def test_rate_limit_is_retried_and_a_bad_token_fails_loudly(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)  # Retry-After waits, wherever they happen
    monkeypatch.setattr("src.rag.services.extraction.time.sleep", lambda s: None)
    real = _atlassian([])
    first = iter([httpx.Response(429, headers={"Retry-After": "1"})])
    client = jira.JiraClient("acc-1", transport=httpx.MockTransport(lambda r: next(first, None) or real(r)))
    assert len(jira.fetch_documents(client, since_days=30)) == 2

    expired = jira.JiraClient("acc-0", transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"message": "Unauthorized"})))
    with pytest.raises(jira.JiraError, match="Unauthorized"):
        jira.fetch_documents(expired, since_days=30)
