"""Unit tests for Pydantic model validation and type coercion."""
from datetime import datetime, timezone
import pytest
from pydantic import ValidationError

from src.rag.models.schemas import SourceType, ContentModality, TaskStage, WebhookEventType
from src.rag.models.documents import (
    DocumentMetadata,
    ImageReference,
    NormalizedDocument,
    ChunkRecord,
    EmbeddingRecord,
)
from src.rag.models.api import (
    DocumentSubmissionRequest,
    TaskStatusResponse,
    SearchRequest,
    SearchResultItem,
    SearchResponse,
    WebhookRegistrationRequest,
    WebhookRegistrationResponse,
    WebhookPayload,
)


def test_document_metadata_defaults():
    meta = DocumentMetadata(
        source_type=SourceType.EMAIL,
        source_document_id="email-101",
    )
    assert meta.source_type == SourceType.EMAIL
    assert meta.source_document_id == "email-101"
    assert meta.author is None
    assert meta.extra == {}


def test_normalized_document_creation():
    meta = DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-1",
        title="Engineering Handbook",
    )
    doc = NormalizedDocument(
        document_id="doc-uuid-1",
        title="Engineering Handbook",
        body_text="All about systems.",
        metadata=meta,
        source_reference="https://wiki.corp/eng",
        raw_content_hash="a591a6d40bf420404a011733cfb7b190d62c65bf0bcda32b57b277d9ad9f146e",
    )
    assert doc.document_id == "doc-uuid-1"
    assert doc.image_references == []
    assert len(doc.raw_content_hash) == 64


def test_chunk_record_validation():
    chunk = ChunkRecord(
        chunk_id="chunk-uuid-1",
        document_id="doc-uuid-1",
        text="Sample chunk content.",
        modality=ContentModality.TEXT,
        chunk_index=0,
        total_chunks=1,
        char_offset=0,
        token_count=4,
    )
    assert chunk.chunk_index == 0
    assert chunk.modality == ContentModality.TEXT


def test_embedding_record():
    meta = DocumentMetadata(source_type=SourceType.MESSAGING, source_document_id="msg-1")
    emb = EmbeddingRecord(
        chunk_id="chunk-1",
        document_id="doc-1",
        chunk_text="Parent chunk text.",
        embedded_text="Title | messaging | \nChild text.",
        vector=[0.1] * 384,
        metadata=meta,
        modality=ContentModality.TEXT,
        chunk_index=0,
        total_chunks=1,
        embedding_model="test-model",
    )
    assert len(emb.vector) == 384
    assert emb.modality == ContentModality.TEXT


def test_api_models():
    sub = DocumentSubmissionRequest(
        source_type=SourceType.TICKETING,
        source_document_id="TICK-42",
        content="Bug in payment gateway",
    )
    assert sub.source_type == SourceType.TICKETING
    assert sub.content == "Bug in payment gateway"

    now = datetime.now(timezone.utc)
    status = TaskStatusResponse(
        task_id="task-123",
        status=TaskStage.QUEUED,
        stage=TaskStage.QUEUED,
        status_url="/api/v1/tasks/task-123",
        created_at=now,
        updated_at=now,
    )
    assert status.status == TaskStage.QUEUED
    assert status.error is None
