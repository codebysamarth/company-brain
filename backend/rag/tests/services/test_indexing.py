"""Indexing module: one pipeline (normalize -> parent/child chunk -> parent rows -> embed children -> points)."""
from unittest.mock import patch

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.config.settings import settings
from src.rag.db.models import Base, ChunkDBRecord, DocumentRecord, TaskRecord
from src.rag.models.documents import DocumentMetadata
from src.rag.models.schemas import SourceType, TaskStage
from src.rag.services.indexing import index_document, preview_document, reembed_all
from src.rag.services.task_service import TaskService
from src.rag.services.vector_store import QdrantVectorStore

TEXT = "Quarterly security review. All VPN certificates rotate on Friday. Contact the infra team for access."


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


@pytest.fixture
def store():
    return QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name="test_indexing")


def _row(db, source_type="wiki", source_id="page-1"):
    doc = DocumentRecord(source_type=source_type, source_document_id=source_id, raw_content_hash=f"h-{source_type}-{source_id}",
                         status=TaskStage.QUEUED.value, chunk_count=0)
    db.add(doc)
    db.commit()
    return doc


def _meta(source_type=SourceType.WIKI, source_id="page-1"):
    return DocumentMetadata(source_type=source_type, source_document_id=source_id, title="Security review")


def _index(db, store, doc, text=TEXT, meta=None):
    task = TaskService.create_task(db, document_id=doc.id)
    return index_document(db, store, task.id, text, meta or _meta()), task


def test_index_document_writes_both_stores_keyed_by_row_id(db, store):
    doc = _row(db)

    indexed, task = _index(db, store, doc)

    db.refresh(task)
    assert [h["stage"] for h in task.status_history] == [
        s.value for s in (TaskStage.QUEUED, TaskStage.TRANSFORMING, TaskStage.CHUNKING, TaskStage.EMBEDDING,
                          TaskStage.INDEXING, TaskStage.COMPLETED)
    ]
    db.refresh(doc)
    assert doc.status == TaskStage.COMPLETED.value
    assert doc.title == "Security review"
    assert doc.chunk_count == len(indexed.chunks) > 0
    assert db.query(ChunkDBRecord).filter_by(document_id=doc.id).count() == doc.chunk_count
    assert {c.chunk_id for c in indexed.chunks} == {f"{doc.id}_chunk_{i}" for i in range(doc.chunk_count)}
    assert store.document_ids() == {doc.id}
    assert store.count_document_points(doc.id) == len(indexed.embeddings) >= doc.chunk_count
    assert {r.chunk_text for r in indexed.embeddings} == {c.text for c in indexed.chunks}


def test_index_document_is_not_completed_until_qdrant_holds_every_point(db, store):
    """Req 6.5: an upsert Qdrant acknowledged but did not store must not complete the task."""
    doc = _row(db)
    with patch.object(store, "count_document_points", return_value=0):
        with pytest.raises(RuntimeError, match="0 points"):
            _index(db, store, doc)

    db.refresh(doc)
    assert doc.status == TaskStage.INDEXING.value  # the caller marks it failed


def test_reindex_replaces_rows_and_points(db, store):
    doc = _row(db)
    _index(db, store, doc)
    indexed, _ = _index(db, store, doc)

    db.refresh(doc)
    assert db.query(ChunkDBRecord).filter_by(document_id=doc.id).count() == doc.chunk_count
    assert store.count_document_points(doc.id) == len(indexed.embeddings)


def test_same_source_id_in_two_source_types_keeps_both_documents(db, store):
    wiki, email = _row(db, "wiki", "shared-1"), _row(db, "email", "shared-1")
    _index(db, store, wiki, meta=_meta(SourceType.WIKI, "shared-1"))
    _index(db, store, email, "Different email body about payroll dates.", _meta(SourceType.EMAIL, "shared-1"))

    assert store.document_ids() == {wiki.id, email.id}
    assert store.count_document_points(wiki.id) > 0 and store.count_document_points(email.id) > 0


def test_preview_document_touches_no_store(db, store):
    indexed = preview_document("page-1", TEXT, _meta())

    assert indexed.chunks and len(indexed.embeddings) >= len(indexed.chunks)
    assert db.query(ChunkDBRecord).count() == 0
    assert store.client.get_collections().collections == []


# --- BUG-008: embedding-model migration into a new collection -------------------------------------------------------

@pytest.fixture
def target(store):
    return QdrantVectorStore(client=store.client, collection_name="test_indexing_new_model")


def test_reembed_copies_every_document_into_target_with_current_model(db, store, target):
    doc = _row(db)
    _index(db, store, doc)
    source_records = store.document_records(doc.id)

    report = reembed_all(db, store, target)

    assert report.reembedded == [doc.id] and not report.failed and not report.skipped
    assert report.target_points == report.expected_points == len(source_records)
    assert report.foreign_model_points == 0
    copied = target.document_records(doc.id)
    keep = {"chunk_id", "document_id", "chunk_text", "embedded_text", "metadata", "modality", "chunk_index", "total_chunks"}
    assert [r.model_dump(include=keep) for r in copied] == [r.model_dump(include=keep) for r in source_records]
    assert all(r.embedding_model == settings.EMBEDDING_MODEL and len(r.vector) == 384 for r in copied)
    assert store.count_document_points(doc.id) == len(source_records)  # the source is never written
    db.refresh(doc)
    assert doc.status == TaskStage.COMPLETED.value


def test_reembed_rerun_leaves_no_duplicates(db, store, target):
    doc = _row(db)
    _index(db, store, doc)

    reembed_all(db, store, target)
    report = reembed_all(db, store, target)

    assert report.target_points == store.count_document_points(doc.id) == target.count_document_points(doc.id)


def test_reembed_document_missing_from_source_is_failed_not_completed(db, store, target):
    store.init_collection()
    doc = _row(db)
    doc.status, doc.chunk_count = TaskStage.COMPLETED.value, 2  # Postgres says indexed, but the source has no points
    db.commit()

    report = reembed_all(db, store, target)

    assert list(report.failed) == [doc.id] and "no points" in report.failed[doc.id]
    db.refresh(doc)
    assert doc.status == TaskStage.FAILED.value
    assert target.count_document_points(doc.id) == 0


def test_reembed_write_failure_is_reported_and_never_completed(db, store, target):
    doc = _row(db)
    _index(db, store, doc)

    with patch.object(target, "upsert_document_embeddings", side_effect=RuntimeError("qdrant down")):
        report = reembed_all(db, store, target)

    assert report.failed == {doc.id: "qdrant down"}
    task = db.query(TaskRecord).filter_by(document_id=doc.id).order_by(TaskRecord.created_at.desc()).first()
    assert [h["stage"] for h in task.status_history][-1] == TaskStage.FAILED.value
    assert TaskStage.COMPLETED.value not in [h["stage"] for h in task.status_history]


def test_reembed_skips_documents_the_pipeline_is_still_writing(db, store, target):
    doc = _row(db)
    doc.status = TaskStage.EMBEDDING.value
    db.commit()

    report = reembed_all(db, store, target)

    assert report.skipped == {doc.id: TaskStage.EMBEDDING.value} and not report.reembedded


def test_images_are_read_during_transformation_and_their_text_indexed():
    """Req 10.1: OCR runs inside the shared pipeline, so the worker and the visualizer preview both get it."""
    def read(refs):
        return [r.model_copy(update={"ocr_text": "Firewall rule FW-2291 approved"}) for r in refs]

    with patch("src.rag.services.indexing.image_analysis.analyze", side_effect=read) as analyze:
        indexed = preview_document("doc-1", TEXT + "\n\n![network diagram](https://img.test/net.png)", _meta())

    analyze.assert_called_once()
    image = [c for c in indexed.chunks if c.modality.value == "image_derived"]
    assert len(image) == 1 and "Text in image: Firewall rule FW-2291 approved" in image[0].text
