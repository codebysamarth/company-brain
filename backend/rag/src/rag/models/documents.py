"""Internal data pipeline models for extraction, transformation, chunking, and embeddings."""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

from src.rag.models.api import SearchResultItem
from src.rag.models.schemas import SourceType, ContentModality


class OAuthGrant(BaseModel):
    """What a source's OAuth install (or a token refresh) yields; stored in the `connections` row."""
    access_token: str
    account: str | None = None  # workspace / site name for the Connect card
    refresh_token: str | None = None  # Jira: access tokens last an hour, the refresh token rotates on every use
    expires_at: datetime | None = None


class DocumentMetadata(BaseModel):
    """Metadata preserved across source ingestion."""
    source_type: SourceType
    source_document_id: str
    author: str | None = None
    timestamp: datetime | None = None
    title: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class ImageReference(BaseModel):
    """Extracted multimodal image reference and context."""
    url: str | None = None
    alt_text: str | None = None
    caption: str | None = None
    surrounding_context: str | None = None
    ocr_text: str | None = None  # text read from the image itself (services/image_analysis)


class DocumentSection(BaseModel):
    """A heading and the cleaned text under it (heading included). Parent chunks never cross sections."""
    heading: str
    text: str


class NormalizedDocument(BaseModel):
    """Cleaned, standardized document ready for chunking and hashing."""
    document_id: str
    title: str
    body_text: str
    metadata: DocumentMetadata
    source_reference: str
    raw_content_hash: str
    image_references: list[ImageReference] = Field(default_factory=list)
    sections: list[DocumentSection] = Field(default_factory=list)


class ChunkRecord(BaseModel):
    """Token-aware text chunk with positional metadata."""
    chunk_id: str
    document_id: str
    text: str
    modality: ContentModality = ContentModality.TEXT
    chunk_index: int
    total_chunks: int
    char_offset: int
    token_count: int


class ChildChunk(BaseModel):
    """A small window inside one parent chunk: the unit that is embedded, keyword-indexed and reranked."""
    chunk_id: str  # "<parent chunk_id>_c<n>"
    parent: ChunkRecord
    text: str  # contextual header ("title > heading | source | date") + the window's text


class ChunkedDocument(BaseModel):
    """`ParentChildChunker` output. Parents are the chunk rows and what search returns; children are the Qdrant points."""
    parents: list[ChunkRecord]
    children: list[ChildChunk]


class EmbeddingRecord(BaseModel):
    """One Qdrant point: a child chunk's vector, plus its parent chunk's text and position for search results."""
    chunk_id: str  # the child's id; point id is uuid5 of it
    document_id: str
    chunk_text: str  # parent chunk text: what search returns
    embedded_text: str  # child text with its header: what was embedded, and what BM25 and the reranker score
    vector: list[float]
    metadata: DocumentMetadata
    modality: ContentModality = ContentModality.TEXT
    chunk_index: int  # the parent's position
    total_chunks: int
    embedding_model: str  # stored on the point, so a collection can be checked for mixed-model vectors


class IndexedDocument(BaseModel):
    """Every intermediate of one indexing run; the worker reports counts, the visualizer renders all of it."""
    normalized: NormalizedDocument
    chunks: list[ChunkRecord]  # parents
    embeddings: list[EmbeddingRecord]  # one per child


class RetrievalCandidate(BaseModel):
    """A child chunk matched by hybrid search: the reranker scores `embedded_text`, callers get the parent `result`."""
    embedded_text: str
    parent_chunk_id: str
    result: SearchResultItem


class SweepReport(BaseModel):
    """What `document_service.sweep_orphans` changed in Qdrant to match Postgres (values are Qdrant document_ids / sources)."""
    deleted: list[str] = Field(default_factory=list)          # points whose Postgres row is gone
    rekeyed: list[str] = Field(default_factory=list)          # legacy visualizer points moved to the row's UUID
    ambiguous: list[str] = Field(default_factory=list)        # legacy key shared by several rows: left untouched
    missing_vectors: list[str] = Field(default_factory=list)  # completed rows with no points: re-ingest them


class ReembedReport(BaseModel):
    """What `indexing.reembed_all` moved into the new model's collection (keys are Postgres document ids)."""
    reembedded: list[str] = Field(default_factory=list)
    failed: dict[str, str] = Field(default_factory=dict)   # id -> error; task and document marked failed
    skipped: dict[str, str] = Field(default_factory=dict)  # id -> status: queued or mid-pipeline, not ours to touch
    expected_points: int = 0       # source points of the re-embedded documents
    target_points: int = 0         # points in the target collection afterwards
    foreign_model_points: int = 0  # target points not tagged with the current model: must be 0


class BatchCompletionEvent(BaseModel):
    """Emitted when extraction of a batch finishes (Req 1.5): succeeded + failed == total."""
    event_type: str = "batch.completed"
    total: int
    succeeded: int
    failed: int
    failures: dict[str, str] = Field(default_factory=dict)  # source_document_id -> error


class BatchExtractionResult(BaseModel):
    """`SourceExtractor.extract_batch` output: what extracted, in submission order, plus the completion event."""
    extracted: list[tuple[str, DocumentMetadata]]
    event: BatchCompletionEvent


class WebhookAttempt(BaseModel):
    """One delivery attempt's outcome. retry_in_seconds is set only while retries remain."""
    delivered: bool
    retry_in_seconds: int | None = None
