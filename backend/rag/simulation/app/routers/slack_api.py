"""
Simulated Slack integration.

Endpoint names and response shapes deliberately echo the real Slack Web
API (`conversations.list`, `conversations.history`, `users.info`,
`files.info`) so a connector written against this sandbox needs only a
base-URL and token swap to point at the genuine Slack API later.
Authentication is via `X-API-Key` (source APIs are otherwise open in this
sandbox — see app/security.py) rather than Slack's OAuth bearer token,
since OAuth simulation would add complexity with no testing value here.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.chaos import maybe_fail
from app.config import settings
from app.database import get_db
from app.models import Persona, SlackChannel, SlackMessage

router = APIRouter(prefix="/sources/slack", tags=["source: slack"])


def _media_url(media_asset_id: str) -> str:
    return f"{settings.public_base_url}/media/{media_asset_id}"


@router.get("/conversations.list")
def conversations_list(db: Session = Depends(get_db)):
    injected = maybe_fail(db, "messaging", "/sources/slack/conversations.list")
    if injected is not None:
        return injected

    channels = db.query(SlackChannel).all()
    return {
        "ok": True,
        "channels": [
            {
                "id": c.id,
                "name": c.name,
                "topic": {"value": c.topic},
                "is_private": c.is_private,
            }
            for c in channels
        ],
    }


@router.get("/conversations.history")
def conversations_history(
    channel: str = Query(...),
    oldest: Optional[float] = Query(default=None, description="unix timestamp"),
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    injected = maybe_fail(db, "messaging", "/sources/slack/conversations.history")
    if injected is not None:
        return injected

    q = db.query(SlackMessage).filter(SlackMessage.channel_id == channel)
    if oldest:
        q = q.filter(SlackMessage.posted_at >= datetime.fromtimestamp(oldest))
    messages = q.order_by(SlackMessage.posted_at.desc()).limit(limit).all()

    return {
        "ok": True,
        "messages": [
            {
                "type": "message",
                "user": m.persona.slack_user_id,
                "username": m.persona.slack_handle,
                "text": m.text,
                "ts": m.slack_ts,
                "thread_ts": m.thread_ts,
                "reactions": [{"name": k, "count": v} for k, v in (m.reactions or {}).items()],
                "files": [
                    {
                        "id": f.id,
                        "title": f.title,
                        "mimetype": f.media.content_type,
                        "url_private": _media_url(f.media_asset_id),
                        "alt_txt": f.media.alt_text,
                    }
                    for f in m.files
                ],
            }
            for m in messages
        ],
        "has_more": False,
    }


@router.get("/users.info")
def users_info(user: str = Query(...), db: Session = Depends(get_db)):
    injected = maybe_fail(db, "messaging", "/sources/slack/users.info")
    if injected is not None:
        return injected

    persona = db.query(Persona).filter(Persona.slack_user_id == user).first()
    if not persona:
        return {"ok": False, "error": "user_not_found"}
    return {
        "ok": True,
        "user": {
            "id": persona.slack_user_id,
            "name": persona.slack_handle,
            "real_name": persona.full_name,
            "profile": {"email": persona.email, "title": persona.role},
        },
    }
