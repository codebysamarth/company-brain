"""Pull every manager's connected apps (Slack, Notion, Gmail, Jira), plus the company .env sources, into the ingestion API.

Shared by `scripts/sync_sources.py` (on demand) and the `sync_sources` Celery task (every SOURCE_SYNC_INTERVAL_HOURS,
and once per app right after a manager connects it). Submissions go through `POST /api/v1/documents`, so auth,
validation and the content-hash dedup apply: an unchanged thread or email comes back `duplicate` and is not re-indexed.
"""
import logging
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx

from src.rag.config.settings import settings
from src.rag.connectors import email_imap, gmail, jira, notion, slack
from src.rag.db.session import session_scope
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.services import connection_service

logger = logging.getLogger(__name__)

Fetch = Callable[[str, int], list[DocumentSubmissionRequest]]  # (token, since_days) -> documents
_FETCH: dict[str, Fetch] = {
    "slack": lambda token, days: slack.fetch_documents(slack.SlackClient(token), settings.SLACK_CHANNELS, days),
    "notion": lambda token, days: notion.fetch_documents(notion.NotionClient(token), days),
    "gmail": lambda token, days: gmail.fetch_documents(gmail.GmailClient(token), days),
    "jira": lambda token, days: jira.fetch_documents(jira.JiraClient(token), days),
}
_REFRESH = {"gmail": gmail, "jira": jira}  # tokens that expire after an hour


def _live_token(manager_id: str, provider: str) -> str:
    """The stored token, refreshed first when it expires within 2 minutes, with the app's {PROVIDER}_CLIENT_ID/SECRET.
    The new pair is stored at once: Atlassian rotates the refresh token on every use. Raises the connector's error
    when the manager revoked the install."""
    with session_scope() as db:
        grant = connection_service.grant(db, manager_id, provider)
        if not grant.refresh_token or (grant.expires_at and grant.expires_at > datetime.now(timezone.utc) + timedelta(minutes=2)):
            return grant.access_token
        prefix = provider.upper()
        fresh = _REFRESH[provider].refresh(grant.refresh_token, getattr(settings, f"{prefix}_CLIENT_ID"),
                                           getattr(settings, f"{prefix}_CLIENT_SECRET"))
        connection_service.save_token(db, manager_id, provider, fresh.access_token, refresh_token=fresh.refresh_token,
                                      expires_at=fresh.expires_at)
        return fresh.access_token


def submit(api: str, key: str, docs: list[DocumentSubmissionRequest],
           transport: httpx.BaseTransport | None = None) -> Counter:
    outcome: Counter = Counter()
    with httpx.Client(base_url=api, headers={"X-API-Key": key}, timeout=60, transport=transport) as client:
        for doc in docs:
            label = f"{doc.source_type.value}:{doc.source_document_id}"
            try:
                r = client.post("/api/v1/documents", json=doc.model_dump(mode="json"))
                outcome[{202: "queued", 200: "duplicate"}.get(r.status_code, f"http {r.status_code}")] += 1
                if r.status_code not in (200, 202):
                    logger.warning("sync %s -> %s %s", label, r.status_code, r.text[:200])
            except httpx.HTTPError as exc:
                outcome["unreachable"] += 1
                logger.warning("sync %s -> %s", label, exc)
    return outcome


def sync(api: str, key: str, since_days: int, manager_id: str | None = None, providers: set[str] | None = None,
         transport: httpx.BaseTransport | None = None) -> dict[str, dict[str, int | str]]:
    """Each connected app independently: one manager's revoked Jira must not stop anyone's Slack.

    manager_id limits the run to that manager's apps (their first sync after connecting); providers to those apps
    ("email" = the IMAP mailbox). Several managers of one Slack workspace share the bot token: read once per run.
    Report keys: "<provider>/<manager name>" per manager, "slack" / "email" for the company .env sources."""
    report: dict[str, dict[str, int | str]] = {}
    done: dict[tuple[str, str], dict[str, int | str]] = {}  # (provider, token) -> result, read once per run

    def run(label: str, provider: str, token: Callable[[], str], fetch: Fetch) -> dict[str, int | str]:
        try:
            value = token()
            if (provider, value) not in done:
                done[(provider, value)] = dict(submit(api, key, fetch(value, since_days), transport))
            result = done[(provider, value)]
        except Exception as exc:  # the source's own failure (auth, network); the next run retries it
            logger.warning("sync %s failed: %s", label, exc)
            result = {"error": str(exc)}
        report[label] = result
        return result

    with session_scope() as db:
        apps = connection_service.connected(db)
    for owner, name, provider in apps:
        if (manager_id and owner != manager_id) or (providers and provider not in providers):
            continue
        result = run(f"{provider}/{name}", provider, lambda: _live_token(owner, provider), _FETCH[provider])
        with session_scope() as db:  # the manager's checklist shows each app's last sync
            connection_service.record_sync(db, owner, provider, result)

    if manager_id is None:  # company-wide credentials from .env
        if settings.SLACK_BOT_TOKEN and (not providers or "slack" in providers):
            run("slack", "slack", lambda: settings.SLACK_BOT_TOKEN, _FETCH["slack"])
        if settings.IMAP_HOST and settings.IMAP_USER and settings.IMAP_PASSWORD and (not providers or "email" in providers):
            run("email", "email", lambda: settings.IMAP_USER, lambda _user, days: email_imap.fetch_documents(
                settings.IMAP_HOST, settings.IMAP_USER, settings.IMAP_PASSWORD, settings.IMAP_FOLDER, days, settings.IMAP_PORT))
    return report
