"""Unit tests for enums and schema constraints."""
import pytest
from src.rag.models.schemas import SourceType, ContentModality, WebhookEventType, TaskStage


def test_source_type_values():
    assert SourceType.EMAIL == "email"
    assert SourceType.MESSAGING == "messaging"
    assert SourceType.TICKETING == "ticketing"
    assert SourceType.WIKI == "wiki"


def test_content_modality_values():
    assert ContentModality.TEXT == "text"
    assert ContentModality.IMAGE_DERIVED == "image_derived"


def test_webhook_event_type_values():
    assert WebhookEventType.DOCUMENT_CREATED == "document.created"
    assert WebhookEventType.DOCUMENT_UPDATED == "document.updated"
    assert WebhookEventType.DOCUMENT_DELETED == "document.deleted"
    assert WebhookEventType.INDEXING_COMPLETED == "indexing.completed"
    assert WebhookEventType.INDEXING_FAILED == "indexing.failed"


def test_task_stage_lifecycle():
    assert TaskStage.QUEUED == "queued"
    assert TaskStage.EXTRACTING == "extracting"
    assert TaskStage.TRANSFORMING == "transforming"
    assert TaskStage.CHUNKING == "chunking"
    assert TaskStage.EMBEDDING == "embedding"
    assert TaskStage.INDEXING == "indexing"
    assert TaskStage.COMPLETED == "completed"
    assert TaskStage.FAILED == "failed"
