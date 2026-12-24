"""Notion API -> one wiki document per page shared with the integration, its blocks rendered as markdown.

Pages come newest-edited first, so a sync stops at the first page older than its look-back window. Images keep only
their caption: an external image URL is whatever a page author typed, so it is never fetched (SSRF).
"""
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from src.rag.connectors import SourceError, request_json, token_grant
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.models.documents import OAuthGrant
from src.rag.models.schemas import SourceType

API_BASE = "https://api.notion.com/v1"
API_VERSION = "2022-06-28"
_MAX_DEPTH = 3  # nested blocks (toggles, sub-bullets) read this deep; child pages are documents of their own
_PREFIX = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- ",
           "numbered_list_item": "1. ", "quote": "> "}


class NotionError(SourceError):
    """Notion refused the request (bad token, page not shared, invalid code ...)."""


class NotionClient:
    def __init__(self, token: str, base_url: str = API_BASE, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url, timeout=30, transport=transport,
                                  headers={"Authorization": f"Bearer {token}", "Notion-Version": API_VERSION})

    def request(self, method: str, path: str, **kwargs) -> dict:
        return request_json(self._http, method, path, NotionError, **kwargs)  # Notion allows ~3 requests/s

    def paged(self, path: str, body: dict | None = None) -> Iterator[dict]:
        """Results across pages: POST with `body` (search), else GET (block children)."""
        cursor = None
        while True:
            more = {"start_cursor": cursor} if cursor else {}
            data = (self.request("POST", path, json={**body, **more}) if body is not None
                    else self.request("GET", path, params={"page_size": 100, **more}))
            yield from data.get("results") or []
            if not data.get("has_more"):
                return
            cursor = data.get("next_cursor")


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    return f"{API_BASE}/oauth/authorize?" + urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "state": state,
                                                       "response_type": "code", "owner": "user"})


def exchange_code(code: str, redirect_uri: str, client_id: str, client_secret: str, base_url: str = API_BASE,
                  transport: httpx.BaseTransport | None = None) -> OAuthGrant:
    """OAuth: the install's one-time code -> the access token (it does not expire) and the workspace name. Client
    credentials go as Basic auth."""
    return token_grant(f"{base_url}/oauth/token", NotionError, transport, account_field="workspace_name",
                       auth=(client_id, client_secret),
                       json={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri})


def fetch_documents(client: NotionClient, since_days: int = 7) -> list[DocumentSubmissionRequest]:
    """Every shared page edited in the last since_days, newest first."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
    search = {"filter": {"property": "object", "value": "page"},
              "sort": {"direction": "descending", "timestamp": "last_edited_time"}, "page_size": 100}
    docs = []
    for page in client.paged("/search", search):
        edited = datetime.fromisoformat(page["last_edited_time"].replace("Z", "+00:00"))
        if edited < cutoff:
            break
        if page.get("in_trash") or page.get("archived"):
            continue
        title = _title(page)
        content = "\n".join(_lines(client, page["id"], 0)) or title
        if content.strip():
            docs.append(DocumentSubmissionRequest(
                source_type=SourceType.WIKI, source_document_id=page["id"], content=content, title=title or None,
                timestamp=edited, metadata={"url": page.get("url"), "last_edited_time": page["last_edited_time"]},
            ))
    return docs


def _title(page: dict) -> str:
    for prop in (page.get("properties") or {}).values():
        if prop.get("type") == "title":
            return _plain(prop.get("title")).strip()
    return ""


def _lines(client: NotionClient, block_id: str, depth: int) -> Iterator[str]:
    for block in client.paged(f"/blocks/{block_id}/children"):
        yield from _block_lines(block)
        if block.get("has_children") and depth < _MAX_DEPTH and block["type"] != "child_page":
            yield from _lines(client, block["id"], depth + 1)


def _block_lines(block: dict) -> list[str]:
    kind = block["type"]
    body = block.get(kind) or {}
    text = _plain(body.get("rich_text"))
    if kind == "to_do":
        return [f"[{'x' if body.get('checked') else ' '}] {text}"]
    if kind == "code":
        return [f"```{body.get('language') or ''}", text, "```"]
    if kind in ("image", "file", "pdf", "video"):
        caption = _plain(body.get("caption"))
        return [f"{'Image' if kind == 'image' else 'File'}: {caption}"] if caption else []
    if kind == "divider":
        return ["---"]
    if kind == "child_page":
        return [f"Subpage: {body.get('title', '')}"]
    if kind == "table_row":
        return [" | ".join(_plain(cell) for cell in body.get("cells") or [])]
    return [_PREFIX.get(kind, "") + text] if text else []


def _plain(rich_text: list[dict] | None) -> str:
    return "".join(part.get("plain_text", "") for part in rich_text or [])
