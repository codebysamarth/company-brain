"""Indexing: normalize -> parent/child chunk -> parent chunk rows -> embed children -> Qdrant points, for one
already-registered document.

Also the embedding-model migration (`reembed_all`), which re-embeds stored chunks into a new collection.
The only writer of chunk rows and points. The Celery worker and the visualizer both call it, so point
keying (chunk ids built from the Postgres document id) and write order can't drift between them.
"""
from sqlalchemy.orm import Session

from src.rag.db.models import ChunkDBRecord, DocumentRecord
from src.rag.config.settings import settings
from src.rag.models.documents import (ChunkRecord, DocumentMetadata, EmbeddingRecord, IndexedDocument, NormalizedDocument,
                                     ReembedReport)
from src.rag.models.schemas import TaskStage
from src.rag.services import image_analysis
from src.rag.services.chunking import ParentChildChunker
from src.rag.services.embedding import EmbeddingService
from src.rag.services.task_service import TaskService
from src.rag.services.transformation import TransformationService
from src.rag.services.vector_store import QdrantVectorStore


def _normalize(document_id: str, text: str, metadata: DocumentMetadata) -> NormalizedDocument:
    normalized = TransformationService().normalize_document(
        doc_id=document_id,
        raw_content=text,
        metadata=metadata,
        source_ref=f"{metadata.source_type.value}:{metadata.source_document_id}",
    )
    # Multimodal handling belongs to TRANSFORMING (design doc): read the text written on each image.
    normalized.image_references = image_analysis.analyze(normalized.image_references)
    return normalized


def preview_document(
    document_id: str, text: str, metadata: DocumentMetadata, chunker: ParentChildChunker | None = None
) -> IndexedDocument:
    """Run every stage in memory and write nothing (dashboard preview, duplicates, failed stores)."""
    normalized = _normalize(document_id, text, metadata)
    chunked = (chunker or ParentChildChunker()).chunk_document(normalized)
    embeddings = EmbeddingService().embed_children(chunked.children, metadata)
    return IndexedDocument(normalized=normalized, chunks=chunked.parents, embeddings=embeddings)


def index_document(
    db: Session,
    store: QdrantVectorStore,
    task_id: str,
    text: str,
    metadata: DocumentMetadata,
    *,
    chunker: ParentChildChunker | None = None,
) -> IndexedDocument:
    """Index the task's document into Postgres chunks and Qdrant points, replacing any previous run.

    Every stage commits through TaskService, so progress is visible while it runs. On an exception the
    task keeps its last stage; callers mark it failed (`TaskService.mark_failed`).
    """
    doc: DocumentRecord = TaskService.update_stage(db, task_id, TaskStage.TRANSFORMING).document
    normalized = _normalize(doc.id, text, metadata)

    TaskService.update_stage(db, task_id, TaskStage.CHUNKING)
    chunked = (chunker or ParentChildChunker()).chunk_document(normalized)
    _replace_chunk_rows(db, doc.id, chunked.parents)
    doc.title = normalized.title
    doc.chunk_count = len(chunked.parents)
    db.commit()

    TaskService.update_stage(db, task_id, TaskStage.EMBEDDING)
    embeddings = EmbeddingService().embed_children(chunked.children, metadata)

    TaskService.update_stage(db, task_id, TaskStage.INDEXING)
    # ponytail: ensure the collection exists in case the worker started before the web app
    store.init_collection()
    store.upsert_document_embeddings(doc.id, embeddings)
    _confirm_indexed(store, doc.id, len(embeddings))

    TaskService.update_stage(db, task_id, TaskStage.COMPLETED)
    return IndexedDocument(normalized=normalized, chunks=chunked.parents, embeddings=embeddings)


def reembed_all(db: Session, source: QdrantVectorStore, target: QdrantVectorStore) -> ReembedReport:
    """Re-embed every indexed document from `source` into `target` with the current model. Idempotent; never writes `source`.

    Both collections must use the hybrid child-chunk layout: chunking is not redone, only the dense vectors.

    Run with the API and worker stopped. Documents still queued or mid-pipeline are skipped: their own run writes
    the new collection. A failure marks that task and document failed and moves on.
    """
    report = ReembedReport()
    for doc in db.query(DocumentRecord).order_by(DocumentRecord.created_at).all():
        if doc.status not in (TaskStage.COMPLETED.value, TaskStage.FAILED.value):
            report.skipped[doc.id] = doc.status
            continue
        task = TaskService.create_task(db, document_id=doc.id)
        try:
            embeddings = reembed_document(db, source, target, task.id)
        except Exception as exc:
            TaskService.mark_failed(db, task.id, str(exc))
            report.failed[doc.id] = str(exc)
            continue
        report.reembedded.append(doc.id)
        report.expected_points += len(embeddings)

    target.init_collection()
    report.target_points = target.count_points()
    report.foreign_model_points = target.count_points_from_other_models(settings.EMBEDDING_MODEL)
    return report


def reembed_document(db: Session, source: QdrantVectorStore, target: QdrantVectorStore, task_id: str) -> list[EmbeddingRecord]:
    """Re-embed one document's stored chunks into `target`; completes only once `target` holds all of them.

    Point ids, texts and metadata come from the document's points in `source`, so chunking is untouched and the
    original content is not needed (Postgres keeps only its hash).
    """
    doc: DocumentRecord = TaskService.update_stage(db, task_id, TaskStage.EMBEDDING).document
    records = source.document_records(doc.id)
    if doc.chunk_count and not records:
        raise ValueError(f"source collection has no points for this document, Postgres has {doc.chunk_count} chunks")
    embeddings = EmbeddingService().reembed(records)

    TaskService.update_stage(db, task_id, TaskStage.INDEXING)
    target.init_collection()
    target.upsert_document_embeddings(doc.id, embeddings)
    _confirm_indexed(target, doc.id, len(records))  # a chunk that failed to re-embed fails the document

    TaskService.update_stage(db, task_id, TaskStage.COMPLETED)
    return embeddings


def _confirm_indexed(store: QdrantVectorStore, document_id: str, expected: int) -> None:
    """Req 6.5: the task completes only once Qdrant holds every point of the document."""
    if (stored := store.count_document_points(document_id)) != expected:
        raise RuntimeError(f"Qdrant holds {stored} points for document {document_id}, expected {expected}")


def _replace_chunk_rows(db: Session, document_id: str, chunks: list[ChunkRecord]) -> None:
    db.query(ChunkDBRecord).filter(ChunkDBRecord.document_id == document_id).delete()
    db.add_all(
        ChunkDBRecord(
            document_id=document_id,
            chunk_index=c.chunk_index,
            total_chunks=c.total_chunks,
            char_offset=c.char_offset,
            token_count=c.token_count,
            modality=c.modality.value,
            text=c.text,
        )
        for c in chunks
    )
