"""
Simulated corporate email source.

This is what the ETL Pipeline's `extract_from_source` connector for
SourceType.EMAIL would call against in place of a real IMAP/Graph API
mailbox. Shaped like a minimal REST inbox rather than a real protocol,
since the point is giving the extraction stage something to page through
and retry against — not implementing IMAP.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.chaos import maybe_fail
from app.config import settings
from app.database import get_db
from app.models import EmailMessage

router = APIRouter(prefix="/sources/email", tags=["source: email"])


def _media_url(media_asset_id: str) -> str:
    return f"{settings.public_base_url}/media/{media_asset_id}"


@router.get("/inbox")
def list_inbox(
    since: Optional[datetime] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    injected = maybe_fail(db, "email", "/sources/email/inbox")
    if injected is not None:
        return injected

    q = db.query(EmailMessage).order_by(EmailMessage.sent_at.desc())
    if since:
        q = q.filter(EmailMessage.sent_at >= since)
    messages = q.limit(limit).all()
    return {
        "messages": [
            {
                "id": m.id,
                "message_id": m.message_id,
                "thread_id": m.thread_id,
                "subject": m.subject,
                "from": m.from_persona.email,
                "to": m.to_emails,
                "sent_at": m.sent_at.isoformat(),
                "has_attachments": len(m.attachments) > 0,
            }
            for m in messages
        ],
        "count": len(messages),
    }


@router.get("/messages/{message_id}")
def get_message(message_id: str, db: Session = Depends(get_db)):
    injected = maybe_fail(db, "email", "/sources/email/messages/{id}")
    if injected is not None:
        return injected

    msg = db.get(EmailMessage, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="message not found")
    return {
        "id": msg.id,
        "message_id": msg.message_id,
        "thread_id": msg.thread_id,
        "subject": msg.subject,
        "from": msg.from_persona.email,
        "from_name": msg.from_persona.full_name,
        "to": msg.to_emails,
        "cc": msg.cc_emails,
        "sent_at": msg.sent_at.isoformat(),
        "body_html": msg.body_html,
        "body_text": msg.body_text,
        "attachments": [
            {
                "id": a.id,
                "filename": a.filename,
                "content_type": a.media.content_type,
                "url": _media_url(a.media_asset_id),
                "alt_text": a.media.alt_text,
                "caption": a.media.caption,
                "surrounding_context": a.media.surrounding_context,
            }
            for a in msg.attachments
        ],
    }
