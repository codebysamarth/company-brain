"""Gmail API (Google OAuth, read-only) -> one email document per message.

Replaces the IMAP app password with "Connect Gmail". Each message is fetched in raw RFC 822 form and parsed by
`email_imap.message_to_document`, so a Gmail email has exactly the shape an IMAP one has. Google access tokens last an
hour: the sync refreshes them (`refresh`; Google keeps the refresh token unless the user revokes access).
"""
import base64
from collections.abc import Iterator
from urllib.parse import urlencode

import httpx

from src.rag.connectors import SourceError, email_imap, request_json, token_grant
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.models.documents import OAuthGrant

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"  # read-only: the sync can never send, label or delete mail
# shortcut: a run reads at most the newest 500 messages (the first sync's year of mail can be thousands); a bigger
# inbox history would need paging across runs with a stored cursor.
MAX_MESSAGES = 500


class GmailError(SourceError):
    """Google refused the request (revoked access, Gmail API not enabled, invalid code ...)."""


class GmailClient:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=API_BASE, timeout=30, transport=transport,
                                  headers={"Authorization": f"Bearer {token}"})

    def get(self, path: str, **params) -> dict:
        return request_json(self._http, "GET", path, GmailError, params=params)


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    # offline + consent: Google returns a refresh token (only on a consent screen), so syncs keep working after an hour
    return f"{AUTH_URL}?" + urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
                                       "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})


def exchange_code(code: str, redirect_uri: str, client_id: str, client_secret: str,
                  transport: httpx.BaseTransport | None = None) -> OAuthGrant:
    """The install's one-time code -> access + refresh token; the account is the mailbox address."""
    grant = token_grant(TOKEN_URL, GmailError, transport, data={
        "grant_type": "authorization_code", "code": code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri})
    profile = GmailClient(grant.access_token, transport).get("/profile")
    return grant.model_copy(update={"account": profile.get("emailAddress")})


def refresh(refresh_token: str, client_id: str, client_secret: str, transport: httpx.BaseTransport | None = None) -> OAuthGrant:
    return token_grant(TOKEN_URL, GmailError, transport, data={
        "grant_type": "refresh_token", "client_id": client_id, "client_secret": client_secret, "refresh_token": refresh_token})


def fetch_documents(client: GmailClient, since_days: int = 7, max_messages: int = MAX_MESSAGES) -> list[DocumentSubmissionRequest]:
    """The newest messages of the last since_days (spam and trash excluded by Gmail), as email documents."""
    docs = []
    for message_id in _message_ids(client, f"newer_than:{since_days}d", max_messages):
        raw = client.get(f"/messages/{message_id}", format="raw")["raw"]
        if doc := email_imap.message_to_document(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))):
            docs.append(doc)
    return docs


def _message_ids(client: GmailClient, query: str, limit: int) -> Iterator[str]:
    page_token, seen = None, 0
    while seen < limit:
        page = client.get("/messages", q=query, maxResults=min(100, limit - seen),
                          **({"pageToken": page_token} if page_token else {}))
        for message in (page.get("messages") or [])[: limit - seen]:
            seen += 1
            yield message["id"]
        page_token = page.get("nextPageToken")
        if not page_token:
            return
