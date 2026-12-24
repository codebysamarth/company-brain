"""Unit tests for SQLAlchemy ORM models and session management."""
import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.rag.db.models import (
    Base,
    DocumentRecord,
    ChunkDBRecord,
    TaskRecord,
    WebhookSubscriberRecord,
    WebhookDeliveryLog,
)
from src.rag.models.schemas import SourceType, ContentModality, TaskStage, WebhookEventType


@pytest.fixture
def db_session():
    """Create an isolated in-memory SQLite session for testing models."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def test_document_and_chunk_creation(db_session):
    doc_id = str(uuid.uuid4())
    doc = DocumentRecord(
        id=doc_id,
        source_type=SourceType.EMAIL.value,
        source_document_id="email-test-01",
        title="Weekly Sync",
        raw_content_hash="abc123hash",
        status=TaskStage.QUEUED.value,
        chunk_count=1,
    )
    db_session.add(doc)
    db_session.commit()

    chunk_id = str(uuid.uuid4())
    chunk = ChunkDBRecord(
        id=chunk_id,
        document_id=doc_id,
        chunk_index=0,
        total_chunks=1,
        char_offset=0,
        token_count=12,
        modality=ContentModality.TEXT.value,
        text="Hello team, here is the weekly sync update.",
    )
    db_session.add(chunk)
    db_session.commit()

    retrieved = db_session.query(DocumentRecord).filter_by(id=doc_id).first()
    assert retrieved is not None
    assert len(retrieved.chunks) == 1
    assert retrieved.chunks[0].text == "Hello team, here is the weekly sync update."


def test_content_hash_is_unique(db_session):
    from sqlalchemy.exc import IntegrityError

    for source_id in ("dup-a", "dup-b"):
        db_session.add(DocumentRecord(
            source_type=SourceType.EMAIL.value, source_document_id=source_id,
            raw_content_hash="same-hash", status=TaskStage.QUEUED.value,
        ))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_task_record_lifecycle(db_session):
    task_id = str(uuid.uuid4())
    task = TaskRecord(
        id=task_id,
        stage=TaskStage.QUEUED.value,
        status_history=[{"stage": TaskStage.QUEUED.value, "timestamp": datetime.now(timezone.utc).isoformat()}],
    )
    db_session.add(task)
    db_session.commit()

    retrieved = db_session.query(TaskRecord).filter_by(id=task_id).first()
    assert retrieved is not None
    assert retrieved.stage == TaskStage.QUEUED.value
    assert len(retrieved.status_history) == 1


def test_webhook_subscriber_and_log(db_session):
    sub_id = str(uuid.uuid4())
    sub = WebhookSubscriberRecord(
        id=sub_id,
        url="https://example.com/webhook",
        secret="hashed_secret_123",
        event_types=[WebhookEventType.INDEXING_COMPLETED.value],
        is_healthy=True,
    )
    db_session.add(sub)
    db_session.commit()

    log = WebhookDeliveryLog(
        id=str(uuid.uuid4()),
        subscriber_id=sub_id,
        event_type=WebhookEventType.INDEXING_COMPLETED.value,
        delivered=True,
    )
    db_session.add(log)
    db_session.commit()

    retrieved = db_session.query(WebhookSubscriberRecord).filter_by(id=sub_id).first()
    assert retrieved is not None
    assert len(retrieved.delivery_logs) == 1
    assert retrieved.delivery_logs[0].delivered is True
