"""Slack Web API -> one messaging document per thread (a standalone message is a thread of one).

A thread is the unit a reader needs ("what did we decide?"), and its transcript lines carry who and when, so two
"thanks!" messages in different places are different documents for the content-hash dedup. Re-syncing a thread
that gained replies re-ingests it under the same id.
"""
import html
import logging
import re
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlparse

import httpx

from src.rag.config.settings import settings
from src.rag.connectors import image_ref
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.models.documents import OAuthGrant
from src.rag.models.schemas import SourceType
from src.rag.services.extraction import retry_with_backoff

logger = logging.getLogger(__name__)

# What the bot asks for at install: read channels, threads, files and names; join public channels to read them.
BOT_SCOPES = ("channels:history", "channels:read", "channels:join", "groups:history", "groups:read", "files:read",
              "users:read")

_LINK = re.compile(r"<(https?://[^|>]+)\|([^>]+)>")  # <url|label>
_BARE_LINK = re.compile(r"<(https?://[^>]+)>")
_USER = re.compile(r"<@([A-Z0-9]+)(?:\|[^>]*)?>")
_CHANNEL = re.compile(r"<#[A-Z0-9]+\|([^>]*)>")


class SlackError(RuntimeError):
    """Slack answered ok=false (bad token, missing scope, channel not found ...)."""


class _TransientSlackError(SlackError):
    """5xx, rate limit or a garbled body: worth retrying."""


class SlackClient:
    def __init__(self, token: str, base_url: str = settings.SLACK_API_BASE, transport: httpx.BaseTransport | None = None):
        self._token = token
        self._api_host = urlparse(base_url).hostname
        self._http = httpx.Client(base_url=base_url.rstrip("/"), headers={"Authorization": f"Bearer {token}"},
                                  timeout=30, transport=transport)
        self._names: dict[str, str] = {}

    def call(self, method: str, **params) -> dict:
        data = self._get_json(method, params)
        if not data.get("ok"):
            raise SlackError(f"{method}: {data.get('error')}")
        return data

    @retry_with_backoff(max_retries=4, exceptions=(httpx.TransportError, _TransientSlackError))
    def _get_json(self, method: str, params: dict) -> dict:
        """Req 1.4: an unreachable or failing source is retried with backoff (1, 2, 4 s)."""
        response = self._http.get(f"/{method}", params=params)
        if response.status_code == 429:  # Slack rate limits per method and says how long to wait
            time.sleep(int(response.headers.get("Retry-After", "1")))
            raise _TransientSlackError(f"{method}: rate limited")
        if response.status_code >= 500:
            raise _TransientSlackError(f"{method}: HTTP {response.status_code}")
        response.raise_for_status()
        try:
            return response.json()
        except ValueError as exc:
            raise _TransientSlackError(f"{method}: malformed JSON") from exc

    def paged(self, method: str, key: str, **params) -> Iterator[dict]:
        cursor = ""
        while True:
            data = self.call(method, **params, **({"cursor": cursor} if cursor else {}))
            yield from data.get(key) or []
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
            if not cursor:
                return

    def user_name(self, user_id: str | None, fallback: str | None = None) -> str:
        if not user_id:
            return fallback or "unknown"
        if user_id not in self._names:
            try:
                user = self.call("users.info", user=user_id)["user"]
                self._names[user_id] = user.get("real_name") or user.get("name") or user_id
            except (SlackError, httpx.HTTPError):  # no users:read scope, deleted user: keep the id
                self._names[user_id] = fallback or user_id
        return self._names[user_id]

    def download(self, url: str) -> bytes | None:
        """A file's bytes. The bot token is only ever sent to Slack's own hosts (or the configured API host)."""
        host = urlparse(url).hostname or ""
        if not (host == self._api_host or host == "slack.com" or host.endswith(".slack.com")):
            return None
        try:
            response = self._http.get(url, follow_redirects=False)
        except httpx.HTTPError:
            return None
        return response.content if response.status_code == 200 else None


def fetch_documents(client: SlackClient, channels: list[str] | None = None, since_days: int = 7) -> list[DocumentSubmissionRequest]:
    """Every thread with activity in the last since_days of the given channels (default: every public channel, joined
    if needed, plus the private ones the bot was invited to)."""
    oldest = f"{(datetime.now(timezone.utc) - timedelta(days=since_days)).timestamp():.6f}"
    known = {c["id"]: c for c in client.paged("conversations.list", "channels", types="public_channel,private_channel",
                                              exclude_archived="true", limit=200)}
    channel_ids = channels or [cid for cid, c in known.items() if c.get("is_member", True) or _join(client, c)]
    docs: list[DocumentSubmissionRequest] = []
    for channel_id in channel_ids:
        name = known.get(channel_id, {}).get("name") or channel_id
        threads: dict[str, list[dict]] = {}
        for message in client.paged("conversations.history", "messages", channel=channel_id, oldest=oldest, limit=200):
            if message.get("subtype") in ("channel_join", "channel_leave", "bot_add"):
                continue
            root = message.get("thread_ts") or message["ts"]
            if message.get("reply_count") and root == message["ts"]:
                # Real Slack lists only thread roots in history; replies come from conversations.replies.
                threads[root] = list(client.paged("conversations.replies", "messages", channel=channel_id, ts=root, limit=200))
            else:
                threads.setdefault(root, []).append(message)
        docs += [d for root, msgs in threads.items() if (d := _thread_document(client, channel_id, name, root, msgs))]
    return docs


def _join(client: SlackClient, channel: dict) -> bool:
    """Join a public channel so its history can be read (channels:join). Private channels need an invite instead."""
    if channel.get("is_private"):
        return False
    try:
        client.call("conversations.join", channel=channel["id"])
        return True
    except (SlackError, httpx.HTTPError) as exc:  # scope missing, channel archived: read the others
        logger.warning("Slack: could not join #%s: %s", channel.get("name"), exc)
        return False


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    return "https://slack.com/oauth/v2/authorize?" + urlencode({"client_id": client_id, "scope": ",".join(BOT_SCOPES),
                                                                "redirect_uri": redirect_uri, "state": state})


def exchange_code(code: str, redirect_uri: str, client_id: str, client_secret: str, base_url: str = settings.SLACK_API_BASE,
                  transport: httpx.BaseTransport | None = None) -> OAuthGrant:
    """OAuth v2: the install's one-time code -> the bot token (it does not expire) and the workspace name."""
    with httpx.Client(timeout=30, transport=transport) as http:
        data = http.post(f"{base_url.rstrip('/')}/oauth.v2.access", data={
            "code": code, "redirect_uri": redirect_uri, "client_id": client_id, "client_secret": client_secret}).json()
    if not data.get("ok"):
        raise SlackError(f"oauth.v2.access: {data.get('error')}")
    return OAuthGrant(access_token=data["access_token"], account=(data.get("team") or {}).get("name"))


def _thread_document(client: SlackClient, channel_id: str, channel: str, root: str,
                     messages: list[dict]) -> DocumentSubmissionRequest | None:
    messages = sorted({m["ts"]: m for m in messages}.values(), key=lambda m: float(m["ts"]))
    lines, images, authors = [], [], []
    for m in messages:
        author = client.user_name(m.get("user"), m.get("username"))
        authors.append(author)
        text = _plain(client, m.get("text") or "")
        for f in m.get("files") or []:
            data = client.download(f.get("url_private") or "") if (f.get("mimetype") or "").startswith("image/") else None
            if data and (ref := image_ref(data, f["mimetype"], f.get("alt_txt"), f.get("title"))):
                images.append(ref)
            text += f" [file: {f.get('title') or f.get('name') or 'attachment'}]"
        if text.strip():
            lines.append(f"[{_when(m['ts']):%Y-%m-%d %H:%M} UTC] {author}: {text.strip()}")
    if not lines:
        return None
    first = lines[0].split(": ", 1)[1].splitlines()[0][:60]
    return DocumentSubmissionRequest(
        source_type=SourceType.MESSAGING,
        source_document_id=f"{channel_id}:{root}",
        content="\n".join(lines),
        title=f"#{channel}: {first}",
        author=authors[0],
        timestamp=_when(root),
        metadata={"channel": channel, "channel_id": channel_id, "thread_ts": root,
                  "participants": sorted(set(authors)), "message_count": len(lines), "images": images},
    )


def _plain(client: SlackClient, text: str) -> str:
    """Slack mrkdwn to readable text: mentions as names, links as their labels."""
    text = _USER.sub(lambda m: "@" + client.user_name(m.group(1)), text)
    text = _CHANNEL.sub(r"#\1", text)
    text = _LINK.sub(r"\2 (\1)", text)
    text = _BARE_LINK.sub(r"\1", text)
    return html.unescape(text)


def _when(ts: str) -> datetime:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc)
