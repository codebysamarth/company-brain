"""
SQLAlchemy ORM models for the simulation sandbox database.

Design note: this schema deliberately mirrors the *shape* of a real
corporate data estate (people, an email inbox, a Slack workspace, a
ticketing system, shared media) rather than the Metadata_Store schema of
the RAG ingestion service itself (documents/chunks/tasks/webhooks) — those
two databases model different things and must stay separate. See
DESIGN_REASONING.md, section "Why a separate database from the Metadata
Store".
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# ponytail: dialect-safe types ensuring compatibility across PostgreSQL and SQLite
UUIDType = PGUUID(as_uuid=False).with_variant(String(36), 'sqlite')
StringList = ARRAY(String).with_variant(JSON, 'sqlite')


def _uuid() -> str:
    return str(uuid.uuid4())


class SourceType(str, enum.Enum):
    EMAIL = "email"
    MESSAGING = "messaging"   # Slack, matches the real pipeline's SourceType.MESSAGING
    TICKETING = "ticketing"


# ---------------------------------------------------------------------------
# Shared: personas (a consistent cast of simulated employees) & media assets
# ---------------------------------------------------------------------------

class Persona(Base):
    """A simulated employee. Shared across all three sources so the same
    'Priya from Platform' shows up in email, Slack, and tickets, which is
    what makes cross-source RAG retrieval meaningful to test."""

    __tablename__ = "personas"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    full_name: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[str] = mapped_column(String(256), nullable=False, unique=True)
    slack_handle: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    slack_user_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)  # e.g. U0123ABCD
    role: Mapped[str] = mapped_column(String(128), nullable=False)
    department: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class MediaAsset(Base):
    """Generic image store. One row per generated image file, regardless of
    which source it's attached to. Images are synthesized locally (Pillow)
    so the sandbox has zero external dependencies and is fully offline."""

    __tablename__ = "media_assets"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    filename: Mapped[str] = mapped_column(String(256), nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), default="image/png")
    width: Mapped[int] = mapped_column(Integer, default=800)
    height: Mapped[int] = mapped_column(Integer, default=500)
    alt_text: Mapped[str] = mapped_column(Text, nullable=True)
    caption: Mapped[str] = mapped_column(Text, nullable=True)
    surrounding_context: Mapped[str] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(String(64), default="screenshot")  # screenshot | diagram | chart | photo
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


# ---------------------------------------------------------------------------
# Email source
# ---------------------------------------------------------------------------

class EmailMessage(Base):
    __tablename__ = "email_messages"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    message_id: Mapped[str] = mapped_column(String(256), nullable=False, unique=True)  # RFC 5322-ish Message-ID
    thread_id: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    from_persona_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("personas.id"))
    to_emails: Mapped[list[str]] = mapped_column(StringList, default=list)
    cc_emails: Mapped[list[str]] = mapped_column(StringList, default=list)
    subject: Mapped[str] = mapped_column(String(998), nullable=False)  # RFC 5322 line length
    body_html: Mapped[str] = mapped_column(Text, nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    exported: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    exported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    from_persona: Mapped["Persona"] = relationship()
    attachments: Mapped[list["EmailAttachment"]] = relationship(
        back_populates="email", cascade="all, delete-orphan"
    )


class EmailAttachment(Base):
    __tablename__ = "email_attachments"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    email_id: Mapped[str] = mapped_column(
        UUIDType, ForeignKey("email_messages.id", ondelete="CASCADE")
    )
    media_asset_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("media_assets.id"))
    filename: Mapped[str] = mapped_column(String(256), nullable=False)

    email: Mapped["EmailMessage"] = relationship(back_populates="attachments")
    media: Mapped["MediaAsset"] = relationship()


# ---------------------------------------------------------------------------
# Slack (messaging) source
# ---------------------------------------------------------------------------

class SlackChannel(Base):
    __tablename__ = "slack_channels"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. C0123ABCD, Slack-shaped ID
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    topic: Mapped[str] = mapped_column(String(512), default="")
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class SlackMessage(Base):
    __tablename__ = "slack_messages"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    slack_ts: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)  # "1737400000.000200"
    channel_id: Mapped[str] = mapped_column(String(32), ForeignKey("slack_channels.id"), index=True)
    persona_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("personas.id"))
    thread_ts: Mapped[str] = mapped_column(String(32), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    reactions: Mapped[dict] = mapped_column(JSON, default=dict)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    exported: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    exported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    channel: Mapped["SlackChannel"] = relationship()
    persona: Mapped["Persona"] = relationship()
    files: Mapped[list["SlackFile"]] = relationship(back_populates="message", cascade="all, delete-orphan")


class SlackFile(Base):
    __tablename__ = "slack_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # F0123ABCD
    slack_message_id: Mapped[str] = mapped_column(
        UUIDType, ForeignKey("slack_messages.id", ondelete="CASCADE")
    )
    media_asset_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("media_assets.id"))
    title: Mapped[str] = mapped_column(String(256), nullable=False)

    message: Mapped["SlackMessage"] = relationship(back_populates="files")
    media: Mapped["MediaAsset"] = relationship()


# ---------------------------------------------------------------------------
# Ticketing source
# ---------------------------------------------------------------------------

class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    ticket_number: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)  # TCK-10234
    subject: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open")  # open|pending|resolved|closed
    priority: Mapped[str] = mapped_column(String(16), default="normal")  # low|normal|high|urgent
    tags: Mapped[list[str]] = mapped_column(StringList, default=list)
    requester_persona_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("personas.id"))
    assignee_persona_id: Mapped[str] = mapped_column(
        UUIDType, ForeignKey("personas.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exported: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    exported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    requester: Mapped["Persona"] = relationship(foreign_keys=[requester_persona_id])
    assignee: Mapped["Persona"] = relationship(foreign_keys=[assignee_persona_id])
    comments: Mapped[list["TicketComment"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="TicketComment.created_at"
    )


class TicketComment(Base):
    __tablename__ = "ticket_comments"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    ticket_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("tickets.id", ondelete="CASCADE"))
    author_persona_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("personas.id"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    ticket: Mapped["Ticket"] = relationship(back_populates="comments")
    author: Mapped["Persona"] = relationship()
    attachments: Mapped[list["TicketAttachment"]] = relationship(
        back_populates="comment", cascade="all, delete-orphan"
    )


class TicketAttachment(Base):
    __tablename__ = "ticket_attachments"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    comment_id: Mapped[str] = mapped_column(
        UUIDType, ForeignKey("ticket_comments.id", ondelete="CASCADE")
    )
    media_asset_id: Mapped[str] = mapped_column(UUIDType, ForeignKey("media_assets.id"))
    filename: Mapped[str] = mapped_column(String(256), nullable=False)

    comment: Mapped["TicketComment"] = relationship(back_populates="attachments")
    media: Mapped["MediaAsset"] = relationship()


# ---------------------------------------------------------------------------
# Simulation control & observability
# ---------------------------------------------------------------------------

class SimulationConfig(Base):
    """One row per source_type. Read/written by the control API and the
    scheduler; this *is* the state behind the dashboard's per-source
    controls."""

    __tablename__ = "simulation_config"

    source_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    interval_seconds: Mapped[int] = mapped_column(Integer, default=300)
    batch_min: Mapped[int] = mapped_column(Integer, default=1)
    batch_max: Mapped[int] = mapped_column(Integer, default=4)
    image_probability: Mapped[float] = mapped_column(Float, default=0.25)
    failure_rate: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class ExportLog(Base):
    """Every attempt to push a simulated record to a downstream ingestion
    endpoint (the /bridge/export-batch 'pretend it's the 24h pipeline run'
    action), successful or not."""

    __tablename__ = "export_log"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    response_snippet: Mapped[str] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class ChaosEventLog(Base):
    """Record of every injected failure, so the dashboard (and whoever is
    debugging Team 1a's retry logic) can see what was thrown and when."""

    __tablename__ = "chaos_events_log"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(256), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)  # timeout | http_500 | malformed_json
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class MockIngestionReceipt(Base):
    """Inbox for the built-in mock ingestion receiver
    (POST /mock-ingestion/api/v1/documents). Lets you demo/verify the whole
    generate -> export -> 'ingest' loop without Team 1a's service running."""

    __tablename__ = "mock_ingestion_received"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True, default=_uuid)
    task_id: Mapped[str] = mapped_column(UUIDType, default=_uuid)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_document_id: Mapped[str] = mapped_column(String(256), nullable=False)
    title: Mapped[str] = mapped_column(String(1024), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
