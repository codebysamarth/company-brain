"""SQLAlchemy ORM models for PostgreSQL persistence."""
import secrets
import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    String,
    Integer,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    JSON,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utc_now():
    return datetime.now(timezone.utc)


class DocumentRecord(Base):
    """Persisted source document metadata and state."""
    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_type = Column(String(50), nullable=False)
    source_document_id = Column(String(255), nullable=False)
    title = Column(String(500), nullable=True)
    # Unique: identical cleaned text is stored once (services/document_service.py).
    raw_content_hash = Column(String(64), nullable=False, unique=True, index=True)
    status = Column(String(50), nullable=False, default="queued")
    chunk_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("source_type", "source_document_id", name="uq_source_doc"),
    )

    chunks = relationship("ChunkDBRecord", back_populates="document", cascade="all, delete-orphan")
    tasks = relationship("TaskRecord", back_populates="document", cascade="all, delete-orphan")


class ChunkDBRecord(Base):
    """Persisted individual document chunk."""
    __tablename__ = "chunks"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    total_chunks = Column(Integer, nullable=False)
    char_offset = Column(Integer, nullable=False)
    token_count = Column(Integer, nullable=False)
    modality = Column(String(50), nullable=False, default="text")
    text = Column(Text, nullable=False)

    document = relationship("DocumentRecord", back_populates="chunks")


class TaskRecord(Base):
    """Asynchronous ingestion pipeline task status and audit history."""
    __tablename__ = "tasks"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True)
    stage = Column(String(50), nullable=False, default="queued")
    status_history = Column(JSON, nullable=False, default=list)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    document = relationship("DocumentRecord", back_populates="tasks")


class WebhookSubscriberRecord(Base):
    """Subscribed client webhook configurations."""
    __tablename__ = "webhook_subscribers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    url = Column(String(2048), nullable=False)
    secret = Column(String(256), nullable=False)  # plaintext: HMAC signing needs the key itself, a hash cannot sign
    event_types = Column(JSON, nullable=False, default=list)
    is_healthy = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    delivery_logs = relationship("WebhookDeliveryLog", back_populates="subscriber", cascade="all, delete-orphan")


class WebhookDeliveryLog(Base):
    """Audit log of outbound webhook delivery attempts."""
    __tablename__ = "webhook_delivery_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    subscriber_id = Column(String(36), ForeignKey("webhook_subscribers.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(100), nullable=False)
    document_id = Column(String(36), nullable=True)
    attempts = Column(Integer, nullable=False, default=1)
    last_error = Column(Text, nullable=True)
    delivered = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    subscriber = relationship("WebhookSubscriberRecord", back_populates="delivery_logs")


class ManagerRecord(Base):
    """A manager who connects their own apps through one onboarding link, /onboard/{id}."""
    __tablename__ = "managers"

    id = Column(String(64), primary_key=True, default=lambda: secrets.token_urlsafe(24))  # the link's secret part
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    connections = relationship("ConnectionRecord", back_populates="manager", cascade="all, delete-orphan")


class ConnectionRecord(Base):
    """One manager's connected app (slack, notion, gmail, jira): its OAuth token, a pending install state, the last sync."""
    __tablename__ = "connections"

    manager_id = Column(String(64), ForeignKey("managers.id", ondelete="CASCADE"), primary_key=True)
    provider = Column(String(20), primary_key=True)
    access_token = Column(Text, nullable=True)  # plaintext: the sync calls the source with it; never returned or logged
    refresh_token = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    account = Column(String(255), nullable=True)  # workspace / mailbox / site name shown on the card
    connected_at = Column(DateTime(timezone=True), nullable=True)
    oauth_state = Column(String(64), nullable=True)  # CSRF guard of an install in progress, single use
    oauth_state_expires_at = Column(DateTime(timezone=True), nullable=True)
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_sync_result = Column(JSON, nullable=True)

    manager = relationship("ManagerRecord", back_populates="connections")
