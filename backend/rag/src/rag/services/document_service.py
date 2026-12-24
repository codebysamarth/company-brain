"""Document lifecycle across both stores: register (content-hash dedup), delete, and the Postgres -> Qdrant sync sweep.

Registering and deleting emit the document.* webhook events; the worker emits the indexing.* ones.
"""
from collections import defaultdict

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.rag.db.models import DocumentRecord
from src.rag.models.documents import SweepReport
from src.rag.models.schemas import SourceType, TaskStage, WebhookEventType
from src.rag.services import webhook_service
from src.rag.services.vector_store import QdrantVectorStore

# doc.status values while a worker is writing chunks/vectors; deleting then would race the worker.
_IN_PROGRESS = {s.value for s in (TaskStage.EXTRACTING, TaskStage.TRANSFORMING, TaskStage.CHUNKING,
                                  TaskStage.EMBEDDING, TaskStage.INDEXING)}


class DocumentBusyError(Exception):
    """The ingestion pipeline is still writing this document."""


def _find_by_hash(db: Session, content_hash: str) -> DocumentRecord | None:
    return db.query(DocumentRecord).filter(DocumentRecord.raw_content_hash == content_hash).first()


def find_document(db: Session, source_type: SourceType, source_document_id: str) -> DocumentRecord | None:
    return (
        db.query(DocumentRecord)
        .filter(DocumentRecord.source_type == source_type.value, DocumentRecord.source_document_id == source_document_id)
        .first()
    )


def register_document(
    db: Session,
    source_type: SourceType,
    source_document_id: str,
    title: str | None,
    content_hash: str,
) -> tuple[DocumentRecord, bool]:
    """Insert or update the document row for this content. Returns (doc, is_duplicate); a duplicate writes nothing.

    Same text from any source type is one document. Re-sending an id with changed text re-ingests it.
    """
    doc = find_document(db, source_type, source_document_id)
    existing = _find_by_hash(db, content_hash)
    # A failed doc re-sent under its own id is a retry, not a duplicate.
    if existing and not (existing is doc and doc.status == TaskStage.FAILED.value):
        # ponytail: if doc A is edited to text identical to doc B, this answers "duplicate of B" and A keeps its old text.
        return existing, True

    event = WebhookEventType.DOCUMENT_UPDATED if doc else WebhookEventType.DOCUMENT_CREATED
    if doc is None:
        doc = DocumentRecord(source_type=source_type.value, source_document_id=source_document_id, chunk_count=0)
        db.add(doc)
    doc.raw_content_hash = content_hash  # status moves to QUEUED when the caller creates the task
    if title:
        doc.title = title.replace("\x00", "")
    try:
        db.commit()
    except IntegrityError:
        # Lost a race with an identical concurrent submit: the unique index on raw_content_hash picked the winner.
        db.rollback()
        winner = _find_by_hash(db, content_hash)
        if winner is None:
            raise  # a different constraint fired (e.g. same source id racing), not a content duplicate
        return winner, True
    db.refresh(doc)
    webhook_service.emit(db, event, doc.id, TaskStage.QUEUED)
    return doc, False


def delete_document(db: Session, store: QdrantVectorStore, doc: DocumentRecord) -> tuple[int, int]:
    """Remove doc from Qdrant, then Postgres (chunks and tasks cascade). Returns (chunks_deleted, points_deleted).

    Qdrant goes first: if it fails, nothing changed. If Postgres fails after it, the row is left without vectors
    and the same delete call finishes the job. The reverse order could leave searchable vectors for a deleted row.
    """
    if doc.status in _IN_PROGRESS:
        raise DocumentBusyError(f"{doc.source_type}:{doc.source_document_id} is being ingested ({doc.status})")
    # ponytail: a worker that passed this check could still upsert after us; the worker-start sweep removes those points.
    points = store.count_document_points(doc.id)
    store.delete_documents([doc.id])
    chunks = len(doc.chunks)
    doc_id, last_status = doc.id, TaskStage(doc.status)
    db.delete(doc)
    db.commit()
    webhook_service.emit(db, WebhookEventType.DOCUMENT_DELETED, doc_id, last_status)
    return chunks, points


def sweep_orphans(db: Session, store: QdrantVectorStore) -> SweepReport:
    """Make Qdrant follow Postgres after deletes that bypassed the API (psql, pgAdmin). Idempotent."""
    docs = db.query(DocumentRecord).all()
    by_source: dict[str, list[DocumentRecord]] = defaultdict(list)
    for doc in docs:
        by_source[doc.source_document_id].append(doc)
    present = store.document_ids()
    row_ids = {doc.id for doc in docs}

    report = SweepReport()
    for key in sorted(present - row_ids):
        owners = by_source.get(key, [])
        if len(owners) > 1:
            report.ambiguous.append(key)
        elif owners and owners[0].id not in present:
            # ponytail: points keyed by source id come from the pre-2026-10-18 visualizer. Delete this branch
            # once every environment has run one sweep.
            store.rekey_document(key, owners[0].id)
            report.rekeyed.append(key)
        else:
            report.deleted.append(key)  # row gone, or a stale legacy copy of a row that has its own points
    if report.deleted:
        store.delete_documents(report.deleted)

    present = store.document_ids()
    report.missing_vectors = [
        f"{doc.source_type}:{doc.source_document_id}" for doc in docs
        if doc.status == TaskStage.COMPLETED.value and doc.chunk_count and doc.id not in present
    ]
    return report
