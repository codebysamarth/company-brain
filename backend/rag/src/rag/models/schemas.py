"""Enumerations and foundational schema types for Enterprise RAG Data Ingestion."""
from enum import Enum


class SourceType(str, Enum):
    """Supported corporate ingestion sources."""
    EMAIL = "email"
    MESSAGING = "messaging"
    TICKETING = "ticketing"
    WIKI = "wiki"


class ContentModality(str, Enum):
    """Modality of extracted content."""
    TEXT = "text"
    IMAGE_DERIVED = "image_derived"


class WebhookEventType(str, Enum):
    """Outbound webhook event types."""
    DOCUMENT_CREATED = "document.created"
    DOCUMENT_UPDATED = "document.updated"
    DOCUMENT_DELETED = "document.deleted"
    INDEXING_COMPLETED = "indexing.completed"
    INDEXING_FAILED = "indexing.failed"


class TaskStatus(str, Enum):
    """What an API client polls for; `TaskStage` is the pipeline step within PROCESSING."""
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskStage(str, Enum):
    """Lifecycle stages for Celery asynchronous ingestion pipeline."""
    QUEUED = "queued"
    EXTRACTING = "extracting"
    TRANSFORMING = "transforming"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXING = "indexing"
    COMPLETED = "completed"
    FAILED = "failed"

    @property
    def status(self) -> TaskStatus:
        return TaskStatus(self.value) if self.value in TaskStatus._value2member_map_ else TaskStatus.PROCESSING
