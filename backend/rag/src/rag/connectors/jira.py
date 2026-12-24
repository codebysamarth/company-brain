"""Jira Cloud (OAuth 2.0 3LO) -> one ticketing document per issue: summary, description and comments.

Access tokens last an hour, so the sync refreshes them first (`refresh`; Atlassian rotates the refresh token on every
use, so the new one must be stored). Issues come from every Jira site the user granted, newest update first, through
the enhanced JQL search; descriptions and comments are Atlassian Document Format, flattened to text here.
"""
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx

from src.rag.connectors import SourceError, request_json, token_grant
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.models.documents import OAuthGrant
from src.rag.models.schemas import SourceType

AUTH_BASE = "https://auth.atlassian.com"
API_BASE = "https://api.atlassian.com"
SCOPES = ("read:jira-work", "read:jira-user", "offline_access")  # offline_access: without it there is no refresh token
_FIELDS = "summary,description,comment,status,priority,issuetype,reporter,assignee,labels,created,updated"
_BASIC_OFFSET = re.compile(r"([+-]\d\d)(\d\d)$")  # Jira writes +0530; fromisoformat wants +05:30


class JiraError(SourceError):
    """Atlassian refused the request (expired or revoked token, missing scope, invalid code ...)."""


class JiraClient:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(timeout=30, transport=transport, headers={"Authorization": f"Bearer {token}",
                                                                           "Accept": "application/json"})

    def get(self, url: str, **params) -> dict | list:
        return request_json(self._http, "GET", url, JiraError, params=params)

    def sites(self) -> list[dict]:
        """The Jira sites (cloud ids) this token may read."""
        return [s for s in self.get(f"{API_BASE}/oauth/token/accessible-resources")
                if any("jira" in scope for scope in s.get("scopes") or [])]


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    return f"{AUTH_BASE}/authorize?" + urlencode({
        "audience": "api.atlassian.com", "client_id": client_id, "scope": " ".join(SCOPES), "redirect_uri": redirect_uri,
        "state": state, "response_type": "code", "prompt": "consent"})


def _token(body: dict, transport: httpx.BaseTransport | None) -> OAuthGrant:
    return token_grant(f"{AUTH_BASE}/oauth/token", JiraError, transport, json=body)


def exchange_code(code: str, redirect_uri: str, client_id: str, client_secret: str,
                  transport: httpx.BaseTransport | None = None) -> OAuthGrant:
    """The install's one-time code -> access + refresh token; the account is the (first) granted site's name."""
    grant = _token({"grant_type": "authorization_code", "client_id": client_id, "client_secret": client_secret,
                    "code": code, "redirect_uri": redirect_uri}, transport)
    sites = JiraClient(grant.access_token, transport).sites()
    return grant.model_copy(update={"account": ", ".join(s["name"] for s in sites) or None})


def refresh(refresh_token: str, client_id: str, client_secret: str, transport: httpx.BaseTransport | None = None) -> OAuthGrant:
    """A new access token and a new (rotated) refresh token; the old refresh token stops working."""
    return _token({"grant_type": "refresh_token", "client_id": client_id, "client_secret": client_secret,
                   "refresh_token": refresh_token}, transport)


def fetch_documents(client: JiraClient, since_days: int = 7) -> list[DocumentSubmissionRequest]:
    """Every issue updated in the last since_days, on every granted site."""
    docs = []
    for site in client.sites():
        for issue in _issues(client, site["id"], f"updated >= -{since_days}d ORDER BY updated DESC"):
            docs.append(_issue_document(issue, site))
    return docs


def _issues(client: JiraClient, cloud_id: str, jql: str) -> Iterator[dict]:
    token = None
    while True:
        page = client.get(f"{API_BASE}/ex/jira/{cloud_id}/rest/api/3/search/jql", jql=jql, fields=_FIELDS, maxResults=100,
                          **({"nextPageToken": token} if token else {}))
        yield from page.get("issues") or []
        token = page.get("nextPageToken")
        if page.get("isLast", True) or not token:
            return


def _issue_document(issue: dict, site: dict) -> DocumentSubmissionRequest:
    f = issue["fields"]
    title = f"{issue['key']}: {f.get('summary') or ''}".strip()
    lines = _adf_lines(f.get("description"))
    # ponytail: comments come embedded in the search result (Jira returns the first page of them, typically 20+).
    comments = [f"[{_when(c['created']):%Y-%m-%d %H:%M} UTC] {_name(c.get('author'))}: {' '.join(_adf_lines(c.get('body')))}"
                for c in (f.get("comment") or {}).get("comments") or []]
    if comments:
        lines += ["", "Comments:", *comments]
    return DocumentSubmissionRequest(
        source_type=SourceType.TICKETING, source_document_id=issue["key"], content="\n".join(lines) or title, title=title,
        author=_name(f.get("reporter")) or None, timestamp=_when(f["created"]) if f.get("created") else None,
        metadata={"status": (f.get("status") or {}).get("name"), "priority": (f.get("priority") or {}).get("name"),
                  "issue_type": (f.get("issuetype") or {}).get("name"), "assignee": _name(f.get("assignee")) or None,
                  "tags": f.get("labels") or [], "url": f"{site.get('url', '')}/browse/{issue['key']}",
                  "site": site.get("name"), "updated": f.get("updated")},
    )


def _adf_lines(node: dict | None) -> list[str]:
    """Atlassian Document Format -> text lines: one per paragraph, heading or line break; list items as "- "."""
    lines: list[str] = []

    def walk(n: dict, prefix: str) -> None:
        kind = n.get("type")
        if kind in ("paragraph", "heading", "codeBlock"):
            current = [""]
            for child in n.get("content") or []:
                if child.get("type") == "hardBreak":
                    current.append("")
                elif child.get("type") == "text":
                    first, *more = child.get("text", "").split("\n")  # code blocks keep their newlines in text
                    current[-1] += first
                    current += more
                elif child.get("type") in ("mention", "emoji", "inlineCard"):
                    current[-1] += (child.get("attrs") or {}).get("text") or (child.get("attrs") or {}).get("url") or ""
            lines.extend(prefix + line for line in current if line.strip())
        elif kind == "listItem":
            for i, child in enumerate(n.get("content") or []):
                walk(child, "- " if i == 0 else "  ")
        else:  # doc, lists, blockquote, panel, table: their children carry the text; media has none
            for child in n.get("content") or []:
                walk(child, prefix)

    if node:
        walk(node, "")
    return lines


def _when(value: str) -> datetime:
    return datetime.fromisoformat(_BASIC_OFFSET.sub(r"\1:\2", value.replace("Z", "+00:00"))).astimezone(timezone.utc)


def _name(person: dict | None) -> str:
    return (person or {}).get("displayName") or ""
