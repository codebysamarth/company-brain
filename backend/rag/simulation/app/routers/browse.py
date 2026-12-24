"""Read-only listing endpoints for the dashboard's data browser tab. Not
part of the "ingestion output" contract — just human-facing convenience."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EmailMessage, SlackMessage, Ticket

router = APIRouter(prefix="/browse", tags=["browse (dashboard data)"])


@router.get("/email")
def browse_email(limit: int = 25, db: Session = Depends(get_db)):
    rows = db.query(EmailMessage).order_by(EmailMessage.sent_at.desc()).limit(limit).all()
    return [
        {
            "id": m.id,
            "subject": m.subject,
            "from": m.from_persona.email,
            "sent_at": m.sent_at.isoformat(),
            "exported": m.exported,
            "has_attachments": len(m.attachments) > 0,
            "attachment_urls": [f"/media/{a.media_asset_id}" for a in m.attachments],
        }
        for m in rows
    ]


@router.get("/slack")
def browse_slack(limit: int = 25, db: Session = Depends(get_db)):
    rows = db.query(SlackMessage).order_by(SlackMessage.posted_at.desc()).limit(limit).all()
    return [
        {
            "id": m.id,
            "channel": m.channel.name,
            "author": m.persona.slack_handle,
            "text": m.text,
            "posted_at": m.posted_at.isoformat(),
            "exported": m.exported,
            "file_urls": [f"/media/{f.media_asset_id}" for f in m.files],
        }
        for m in rows
    ]


@router.get("/tickets")
def browse_tickets(limit: int = 25, db: Session = Depends(get_db)):
    rows = db.query(Ticket).order_by(Ticket.updated_at.desc()).limit(limit).all()
    return [
        {
            "id": t.id,
            "ticket_number": t.ticket_number,
            "subject": t.subject,
            "status": t.status,
            "priority": t.priority,
            "requester": t.requester.email,
            "comment_count": len(t.comments),
            "updated_at": t.updated_at.isoformat(),
            "exported": t.exported,
        }
        for t in rows
    ]
