"""
Simulated ticketing system, shaped like a minimal Zendesk/Jira-style REST
API — what the ETL Pipeline's SourceType.TICKETING connector extracts from.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.chaos import maybe_fail
from app.config import settings
from app.database import get_db
from app.models import Ticket

router = APIRouter(prefix="/sources/tickets", tags=["source: tickets"])


def _media_url(media_asset_id: str) -> str:
    return f"{settings.public_base_url}/media/{media_asset_id}"


@router.get("")
def list_tickets(
    since: Optional[datetime] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    injected = maybe_fail(db, "ticketing", "/sources/tickets")
    if injected is not None:
        return injected

    q = db.query(Ticket).order_by(Ticket.updated_at.desc())
    if since:
        q = q.filter(Ticket.updated_at >= since)
    if status:
        q = q.filter(Ticket.status == status)
    tickets = q.limit(limit).all()
    return {
        "tickets": [
            {
                "id": t.id,
                "ticket_number": t.ticket_number,
                "subject": t.subject,
                "status": t.status,
                "priority": t.priority,
                "tags": t.tags,
                "requester": t.requester.email,
                "assignee": t.assignee.email if t.assignee else None,
                "created_at": t.created_at.isoformat(),
                "updated_at": t.updated_at.isoformat(),
                "comment_count": len(t.comments),
            }
            for t in tickets
        ],
        "count": len(tickets),
    }


@router.get("/{ticket_id}")
def get_ticket(ticket_id: str, db: Session = Depends(get_db)):
    injected = maybe_fail(db, "ticketing", "/sources/tickets/{id}")
    if injected is not None:
        return injected

    t = db.get(Ticket, ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail="ticket not found")
    return {
        "id": t.id,
        "ticket_number": t.ticket_number,
        "subject": t.subject,
        "description": t.description,
        "status": t.status,
        "priority": t.priority,
        "tags": t.tags,
        "requester": t.requester.email,
        "assignee": t.assignee.email if t.assignee else None,
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
        "comments": [
            {
                "id": c.id,
                "author": c.author.email,
                "body": c.body,
                "is_internal": c.is_internal,
                "created_at": c.created_at.isoformat(),
                "attachments": [
                    {
                        "id": a.id,
                        "filename": a.filename,
                        "url": _media_url(a.media_asset_id),
                        "content_type": a.media.content_type,
                        "alt_text": a.media.alt_text,
                        "caption": a.media.caption,
                        "surrounding_context": a.media.surrounding_context,
                    }
                    for a in c.attachments
                ],
            }
            for c in t.comments
        ],
    }
