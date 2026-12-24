"""
Converts simulated source records into `DocumentSubmissionRequest` objects
— the exact payload shape POST /api/v1/documents expects on the real
Ingestion_Service (see app/schemas.py docstring). This is the seam between
"what this sandbox stores" and "what the RAG pipeline ingests"; every
other module is upstream of this one.

Document boundaries, one document per:
  * email      -> one EmailMessage
  * messaging  -> one SlackMessage
  * ticketing  -> one Ticket, with its full comment thread flattened into
                  the content (a ticket + its replies is naturally one
                  conversation, matching how a real ticketing system's
                  export API would hand it over)

Images are represented twice, deliberately: (a) as markdown image syntax
appended to `content`, so a transformation stage that just parses the body
text for `![...](...)` finds something real, and (b) as a structured
`images` list in `metadata` shaped like the design doc's `ImageReference`
model, for a stage that expects it pre-extracted. Team 1a's real
extraction stage can use whichever it implements first.
"""
from __future__ import annotations

from app.config import settings
from app.models import EmailMessage, SlackMessage, Ticket
from app.schemas import DocumentSubmissionRequest, SourceType


def _media_url(media_asset_id: str) -> str:
    return f"{settings.public_base_url}/media/{media_asset_id}"


def email_to_document(msg: EmailMessage) -> DocumentSubmissionRequest:
    images = []
    content = msg.body_text
    for att in msg.attachments:
        images.append(
            {
                "url": _media_url(att.media_asset_id),
                "alt_text": att.media.alt_text,
                "caption": att.media.caption,
                "surrounding_context": att.media.surrounding_context,
            }
        )
        content += f'\n\n![{att.media.caption}]({_media_url(att.media_asset_id)} "{att.media.alt_text}")'

    metadata = {
        "source_type": "email",
        "author": msg.from_persona.email,
        "timestamp": msg.sent_at.isoformat(),
        "source_document_id": msg.id,
        "title": msg.subject,
        "tags": [],
        "thread_id": msg.thread_id,
        "to": msg.to_emails,
        "cc": msg.cc_emails,
        "raw_html": msg.body_html,
        "images": images,
    }
    return DocumentSubmissionRequest(
        content=content,
        source_type=SourceType.EMAIL,
        metadata=metadata,
        source_document_id=msg.id,
        title=msg.subject,
        author=msg.from_persona.email,
        timestamp=msg.sent_at,
    )


def slack_to_document(msg: SlackMessage) -> DocumentSubmissionRequest:
    images = []
    content = msg.text
    for f in msg.files:
        images.append(
            {
                "url": _media_url(f.media_asset_id),
                "alt_text": f.media.alt_text,
                "caption": f.media.caption,
                "surrounding_context": f.media.surrounding_context,
            }
        )
        content += f'\n\n![{f.media.caption}]({_media_url(f.media_asset_id)} "{f.media.alt_text}")'

    title = f"#{msg.channel.name}: {msg.text[:60]}"
    metadata = {
        "source_type": "messaging",
        "author": msg.persona.email,
        "timestamp": msg.posted_at.isoformat(),
        "source_document_id": msg.slack_ts,
        "title": title,
        "tags": [msg.channel.name],
        "channel": msg.channel.name,
        "channel_id": msg.channel_id,
        "thread_ts": msg.thread_ts,
        "reactions": msg.reactions,
        "images": images,
    }
    return DocumentSubmissionRequest(
        content=content,
        source_type=SourceType.MESSAGING,
        metadata=metadata,
        source_document_id=msg.slack_ts,
        title=title,
        author=msg.persona.email,
        timestamp=msg.posted_at,
    )


def ticket_to_document(ticket: Ticket) -> DocumentSubmissionRequest:
    parts = [f"# {ticket.subject}\n\n{ticket.description}"]
    images = []
    for c in ticket.comments:
        author_label = c.author.full_name + (" (internal note)" if c.is_internal else "")
        parts.append(f"\n\n---\n**{author_label}** ({c.created_at.isoformat()}):\n{c.body}")
        for att in c.attachments:
            images.append(
                {
                    "url": _media_url(att.media_asset_id),
                    "alt_text": att.media.alt_text,
                    "caption": att.media.caption,
                    "surrounding_context": att.media.surrounding_context,
                }
            )
            parts.append(f'\n\n![{att.media.caption}]({_media_url(att.media_asset_id)} "{att.media.alt_text}")')

    content = "".join(parts)
    metadata = {
        "source_type": "ticketing",
        "author": ticket.requester.email,
        "timestamp": ticket.created_at.isoformat(),
        "source_document_id": ticket.ticket_number,
        "title": ticket.subject,
        "tags": ticket.tags,
        "status": ticket.status,
        "priority": ticket.priority,
        "assignee": ticket.assignee.email if ticket.assignee else None,
        "images": images,
    }
    return DocumentSubmissionRequest(
        content=content,
        source_type=SourceType.TICKETING,
        metadata=metadata,
        source_document_id=ticket.ticket_number,
        title=ticket.subject,
        author=ticket.requester.email,
        timestamp=ticket.created_at,
    )
