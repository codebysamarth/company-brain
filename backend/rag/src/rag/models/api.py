"""API Request and Response Pydantic models."""
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.rag.models.schemas import SourceType, ContentModality, TaskStage, TaskStatus, WebhookEventType


class DocumentSubmissionRequest(BaseModel):
    """Payload for submitting a document for ingestion (design doc shape; top-level title/author/timestamp win over
    the same keys in `metadata`)."""
    source_type: SourceType
    source_document_id: str = Field(min_length=1)
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    title: str | None = None
    author: str | None = None
    timestamp: datetime | None = None

    @field_validator("content")
    @classmethod
    def _not_blank(cls, content: str) -> str:
        if not content.strip():
            raise ValueError("content must not be empty")  # Property 23: empty content is a 422
        return content


class DocumentAcceptedResponse(BaseModel):
    """202: document queued for ingestion."""
    task_id: str
    status_url: str


class DocumentDeletedResponse(BaseModel):
    """200: document removed from Qdrant and Postgres (chunks and tasks cascade)."""
    status: Literal["deleted"] = "deleted"
    document_id: str
    source: str  # "<source_type>:<source_document_id>"
    chunks_deleted: int
    points_deleted: int


class DocumentDuplicateResponse(BaseModel):
    """200: identical cleaned text is already stored; nothing was queued."""
    status: Literal["duplicate"] = "duplicate"
    document_id: str
    duplicate_of: str  # "<source_type>:<source_document_id>" of the stored copy


class TaskStatusResponse(BaseModel):
    """Status polling response for an asynchronous ingestion task."""
    task_id: str
    document_id: str | None = None
    status: TaskStatus  # queued | processing | completed | failed
    stage: TaskStage
    error: str | None = None
    status_url: str
    created_at: datetime
    updated_at: datetime


class DocumentResponse(BaseModel):
    """GET /documents/{document_id}: the metadata store's record of one document."""
    document_id: str
    source_type: SourceType
    source_document_id: str
    title: str | None = None
    status: TaskStage
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class SearchFilters(BaseModel):
    """Optional search filters, all ANDed. Unknown keys are a 422, so a misspelled filter never returns unfiltered results."""
    model_config = ConfigDict(extra="forbid")
    source_type: SourceType | None = None
    document_id: str | None = None
    modality: ContentModality | None = None
    date_from: datetime | None = None  # on the document's own timestamp, inclusive
    date_to: datetime | None = None


class SearchRequest(BaseModel):
    """Search query (team 1-B's client shape: query, context, filters)."""
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1)
    # Accepted, not used for ranking: retrieval is evaluated on the query alone (docs/ACCURACY.md).
    context: str | None = Field(default=None, max_length=4000)
    top_k: int = Field(default=10, ge=1, le=100)
    filters: SearchFilters = Field(default_factory=SearchFilters)

    @field_validator("query")
    @classmethod
    def _query_not_blank(cls, query: str) -> str:
        if not query.strip():
            raise ValueError("query must not be blank")  # a whitespace query returned arbitrary results
        return query


class SearchResultItem(BaseModel):
    """Ranked chunk result returned from semantic search."""
    chunk_text: str
    relevance_score: float
    document_id: str
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    chunk_index: int
    total_chunks: int
    modality: ContentModality = ContentModality.TEXT


class SearchResponse(BaseModel):
    """Paginated or ranked list of semantic search results."""
    results: list[SearchResultItem]
    total_count: int  # results returned (<= top_k); hybrid search has no finite match count


class ConnectionStatus(BaseModel):
    """One step of a manager's checklist. The token itself is never part of it."""
    provider: Literal["slack", "notion", "gmail", "jira"]
    connected: bool
    account: str | None = None
    connected_at: datetime | None = None
    last_sync_at: datetime | None = None
    last_sync_result: dict[str, int | str] | None = None


class ManagerCreateRequest(BaseModel):
    """A manager to send an onboarding link to."""
    name: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=255)


class ManagerStatus(BaseModel):
    """A manager, their onboarding link and the four checklist steps (always all four, in checklist order)."""
    id: str
    name: str
    email: str | None = None
    link: str
    created_at: datetime
    connections: list[ConnectionStatus]


class WebhookRegistrationRequest(BaseModel):
    """Payload to register a new webhook subscriber."""
    url: str = Field(pattern=r"^https?://", max_length=2048)
    event_types: list[WebhookEventType] = Field(min_length=1)
    secret: str = Field(min_length=1, max_length=256)  # HMAC-SHA256 key for this subscriber's X-Webhook-Signature


class WebhookRegistrationResponse(BaseModel):
    """A registered subscriber. The secret is write-only and never returned."""
    subscriber_id: str
    url: str
    event_types: list[WebhookEventType]
    is_healthy: bool = True
    created_at: datetime


class WebhookPayload(BaseModel):
    """Outbound HMAC-signed webhook delivery payload."""
    event_type: WebhookEventType
    document_id: str
    timestamp: datetime
    processing_status: TaskStage
    task_id: str | None = None
