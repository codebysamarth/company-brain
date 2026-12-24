"""Notion connector against a fake of the real Notion API (2022-06-28): search, block children, OAuth token."""
import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from src.rag.connectors import notion
from src.rag.models.documents import OAuthGrant
from src.rag.services.extraction import SourceExtractor

NOW = datetime.now(timezone.utc)


def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _text(s: str) -> list[dict]:
    return [{"plain_text": s}]


def _page(pid: str, title: str, days_ago: float, **extra) -> dict:
    return {"object": "page", "id": pid, "last_edited_time": _iso(days_ago), "url": f"https://www.notion.so/{pid}",
            "properties": {"Name": {"type": "title", "title": _text(title)}, "Tags": {"type": "multi_select"}}, **extra}


PAGES = [
    _page("p-sop", "QC pH testing SOP", 1),
    _page("p-trash", "Old draft", 2, in_trash=True),
    _page("p-empty", "Untouched page", 3),
    _page("p-old", "Ancient policy", 400),  # outside the look-back window: the scan stops here
]
BLOCKS = {
    "p-sop": [
        {"id": "b1", "type": "heading_1", "heading_1": {"rich_text": _text("Scope")}},
        {"id": "b2", "type": "paragraph", "paragraph": {"rich_text": _text("Every batch is tested before curing ends.")}},
        {"id": "b3", "type": "bulleted_list_item", "has_children": True,
         "bulleted_list_item": {"rich_text": _text("Reject above pH 10")}},
        {"id": "b4", "type": "to_do", "to_do": {"rich_text": _text("Log the reading"), "checked": True}},
        {"id": "b5", "type": "code", "code": {"rich_text": _text("ph = read_meter()"), "language": "python"}},
        {"id": "b6", "type": "image", "image": {"type": "external", "external": {"url": "http://10.0.0.1/x.png"},
                                                 "caption": _text("Meter calibration chart")}},
        {"id": "b7", "type": "divider", "divider": {}},
    ],
    "b3": [{"id": "b3a", "type": "paragraph", "paragraph": {"rich_text": _text("Quarantine the batch and tell QA.")}}],
    "p-empty": [],
}


def _notion_api(calls: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer secret_tok"
        assert request.headers["Notion-Version"] == notion.API_VERSION
        calls.append(request.url.path)
        if request.url.path == "/v1/search":
            body = json.loads(request.read())
            assert body["filter"] == {"property": "object", "value": "page"}
            assert body["sort"] == {"direction": "descending", "timestamp": "last_edited_time"}
            if body.get("start_cursor") == "c2":
                return httpx.Response(200, json={"results": PAGES[2:], "has_more": False, "next_cursor": None})
            return httpx.Response(200, json={"results": PAGES[:2], "has_more": True, "next_cursor": "c2"})
        block_id = request.url.path.split("/")[3]
        children = BLOCKS[block_id]
        if request.url.params.get("start_cursor") == "more":  # second page of p-sop's children
            return httpx.Response(200, json={"results": children[4:], "has_more": False, "next_cursor": None})
        if block_id == "p-sop":
            return httpx.Response(200, json={"results": children[:4], "has_more": True, "next_cursor": "more"})
        return httpx.Response(200, json={"results": children, "has_more": False, "next_cursor": None})
    return handler


def _client(handler) -> notion.NotionClient:
    return notion.NotionClient("secret_tok", transport=httpx.MockTransport(handler))


def test_pages_become_wiki_documents_with_their_blocks_as_markdown():
    calls: list[str] = []
    docs = notion.fetch_documents(_client(_notion_api(calls)), since_days=30)

    assert [d.source_document_id for d in docs] == ["p-sop", "p-empty"]  # trashed skipped, old page out of window
    sop = docs[0]
    assert sop.title == "QC pH testing SOP" and sop.source_type.value == "wiki"
    assert sop.content.splitlines() == [
        "# Scope",
        "Every batch is tested before curing ends.",
        "- Reject above pH 10",
        "Quarantine the batch and tell QA.",  # nested child block
        "[x] Log the reading",
        "```python",
        "ph = read_meter()",
        "```",
        "Image: Meter calibration chart",  # caption only: external image URLs are never fetched
        "---",
    ]
    assert sop.timestamp.date() == (NOW - timedelta(days=1)).date()
    assert sop.metadata["url"] == "https://www.notion.so/p-sop"
    assert docs[1].content == "Untouched page"  # an empty page still carries its title
    assert "/v1/blocks/p-old/children" not in calls

    _, meta = SourceExtractor.extract(sop.source_type, sop.model_dump(mode="json"))
    assert meta.title == "QC pH testing SOP"


def test_rate_limit_and_server_errors_are_retried(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)  # Retry-After waits, wherever they happen
    monkeypatch.setattr("src.rag.services.extraction.time.sleep", lambda s: None)
    calls: list[str] = []
    real = _notion_api(calls)
    failures = iter([httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(502)])

    def flaky(request):
        return next(failures, None) or real(request)

    assert len(notion.fetch_documents(_client(flaky), since_days=30)) == 2


def test_bad_token_fails_loudly():
    client = _client(lambda r: httpx.Response(401, json={"code": "unauthorized", "message": "API token is invalid."}))
    with pytest.raises(notion.NotionError, match="API token is invalid"):
        notion.fetch_documents(client, since_days=7)


def test_authorize_url_asks_for_a_user_owned_install():
    q = {k: v[0] for k, v in parse_qs(urlparse(notion.authorize_url("cid", "http://localhost:8000/cb", "st8")).query).items()}
    assert urlparse(notion.authorize_url("cid", "x", "s")).netloc == "api.notion.com"
    assert q == {"client_id": "cid", "redirect_uri": "http://localhost:8000/cb", "state": "st8",
                 "response_type": "code", "owner": "user"}


def test_code_exchange_uses_basic_auth_and_returns_the_workspace():
    def token(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/oauth/token"
        assert request.headers["Authorization"] == "Basic " + base64.b64encode(b"cid:csecret").decode()
        assert json.loads(request.read()) == {"grant_type": "authorization_code", "code": "c0de", "redirect_uri": "http://cb"}
        return httpx.Response(200, json={"access_token": "secret_tok", "workspace_name": "Kathica"})

    assert notion.exchange_code("c0de", "http://cb", "cid", "csecret", transport=httpx.MockTransport(token)) == OAuthGrant(access_token="secret_tok", account="Kathica")
    refused = httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(notion.NotionError, match="invalid_grant"):
        notion.exchange_code("bad", "http://cb", "cid", "csecret", transport=refused)
