"""Source connectors: pull real Slack / Notion / Jira / email / files and turn them into `DocumentSubmissionRequest`s.

Connectors are API clients: what they produce goes through `POST /api/v1/documents` like any other submission
(auth, validation, content-hash dedup), so re-running a sync is idempotent. The helpers below are shared by the
OAuth sources (Notion, Jira, Gmail): one JSON request with retries, one OAuth token-endpoint call.
"""
import base64
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from src.rag.config.settings import settings
from src.rag.models.documents import OAuthGrant
from src.rag.services.extraction import retry_with_backoff


class SourceError(RuntimeError):
    """The source refused the request (bad or revoked token, missing scope, invalid code ...)."""


class TransientSourceError(SourceError):
    """Rate limit, 5xx or a garbled body: worth retrying."""


def image_ref(data: bytes, mimetype: str, alt_text: str | None, caption: str | None) -> dict | None:
    """A `metadata.images` entry carrying the image inline as a data: URI, so the worker can OCR it without
    fetching (source files sit behind auth the worker must not hold). None when it is not an image or too big."""
    if not mimetype.startswith("image/") or not data or len(data) > settings.IMAGE_MAX_BYTES:
        return None
    uri = f"data:{mimetype};base64,{base64.b64encode(data).decode()}"
    return {"url": uri, "alt_text": alt_text or caption, "caption": caption}


@retry_with_backoff(max_retries=4, exceptions=(httpx.TransportError, TransientSourceError))
def request_json(http: httpx.Client, method: str, url: str, error: type[SourceError] = SourceError, **kwargs) -> Any:
    """One call to a source's JSON API. Req 1.4: an unreachable or failing source is retried with backoff (1, 2, 4 s);
    a 429 first waits as long as the source asks. Any other 4xx raises `error` with the source's own message."""
    response = http.request(method, url, **kwargs)
    if response.status_code == 429:
        time.sleep(int(response.headers.get("Retry-After", "1")))
        raise TransientSourceError(f"{url}: rate limited")
    if response.status_code >= 500:
        raise TransientSourceError(f"{url}: HTTP {response.status_code}")
    try:
        data = response.json()
    except ValueError as exc:
        raise TransientSourceError(f"{url}: malformed JSON") from exc
    if response.status_code >= 400:
        raise error(f"{url}: {_detail(data) or response.status_code}")
    return data


def token_grant(url: str, error: type[SourceError], transport: httpx.BaseTransport | None = None,
                account_field: str | None = None, **request: Any) -> OAuthGrant:
    """POST to an OAuth token endpoint (`json=` or `data=`, optional `auth=`) -> OAuthGrant. A refresh answer without
    a new refresh token keeps the one that was sent (Google); one with a new token replaces it (Atlassian rotates)."""
    with httpx.Client(timeout=30, transport=transport) as http:
        response = http.post(url, **request)
    data = response.json()
    if response.status_code != 200 or "access_token" not in data:
        raise error(f"{url}: {_detail(data) or response.status_code}")
    sent_refresh = (request.get("json") or request.get("data") or {}).get("refresh_token")
    expires_in = data.get("expires_in")
    return OAuthGrant(
        access_token=data["access_token"], account=data.get(account_field) if account_field else None,
        refresh_token=data.get("refresh_token") or sent_refresh,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=int(expires_in)) if expires_in else None,
    )


def _detail(data: Any) -> str:
    """The human message in a source's error body (Google, Atlassian, Notion and OAuth shapes)."""
    if not isinstance(data, dict):
        return str(data)
    error = data.get("error")
    if isinstance(error, dict):
        return error.get("message") or ""
    return (data.get("message") or data.get("error_description") or error
            or "; ".join(data.get("errorMessages") or []) or data.get("code") or "")
