"""Unit and integration tests for background Celery worker tasks."""
from contextlib import contextmanager
from unittest.mock import patch
import pytest
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.db.models import Base, ChunkDBRecord, DocumentRecord, TaskRecord
from src.rag.models.schemas import SourceType, TaskStage, WebhookEventType
from src.rag.services.document_service import register_document
from src.rag.services.task_service import TaskService
from src.rag.services.transformation import TransformationService
from src.rag.services.vector_store import QdrantVectorStore
from src.rag.workers.tasks import process_document_pipeline


@pytest.fixture
def test_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)


def _doc(db, source_id, status="completed", chunks=2, source_type="email"):
    doc = DocumentRecord(
        source_type=source_type,
        source_document_id=source_id,
        raw_content_hash=f"hash-{source_type}-{source_id}",
        status=status,
        chunk_count=chunks,
    )
    db.add(doc)
    db.flush()
    for i in range(chunks):
        db.add(
            ChunkDBRecord(
                document_id=doc.id,
                chunk_index=i,
                total_chunks=chunks,
                char_offset=0,
                token_count=3,
                modality="text",
                text=f"chunk {i}",
            )
        )
    db.add(TaskRecord(document_id=doc.id, stage=status, status_history=[]))
    db.commit()
    return doc


def test_process_document_pipeline_e2e(test_db):
    """Verify background worker pipeline executes all stages and records audit trail."""
    @contextmanager
    def override_session_scope():
        yield test_db
        test_db.commit()

    raw_payload = {
        "source_type": "email",
        "source_document_id": "email-pipe-001",
        "content": "<p>Hello team, here is the architecture documentation for Sprint 5.</p>",
        "metadata": {"author": "bob@company.com", "title": "Email Pipeline Test"},
    }

    doc, _ = register_document(
        test_db,
        SourceType.EMAIL,
        "email-pipe-001",
        "Email Pipeline Test",
        TransformationService().content_hash(raw_payload["content"]),
    )
    task = TaskService.create_task(test_db, document_id=doc.id)

    memory_qdrant = QdrantClient(location=":memory:")

    with patch("src.rag.workers.tasks.session_scope", override_session_scope), \
         patch("src.rag.workers.tasks.QdrantVectorStore") as mock_qdrant_cls:

        real_store = QdrantVectorStore(client=memory_qdrant, collection_name="test_knowledge")
        mock_qdrant_cls.return_value = real_store

        result = process_document_pipeline(task_id=task.id, raw_payload=raw_payload)

    assert result["status"] == TaskStage.COMPLETED.value
    assert result["total_chunks"] > 0

    # Verify task state machine audit trail
    test_db.refresh(task)
    assert task.stage == TaskStage.COMPLETED.value
    stages_visited = [entry["stage"] for entry in task.status_history]
    assert stages_visited == [
        TaskStage.QUEUED.value,
        TaskStage.EXTRACTING.value,
        TaskStage.TRANSFORMING.value,
        TaskStage.CHUNKING.value,
        TaskStage.EMBEDDING.value,
        TaskStage.INDEXING.value,
        TaskStage.COMPLETED.value,
    ]

    # Verify chunk persistence in DB
    chunks_in_db = test_db.query(ChunkDBRecord).filter_by(document_id=doc.id).all()
    assert len(chunks_in_db) == result["total_chunks"]

    # Verify document updated
    test_db.refresh(doc)
    assert doc.status == TaskStage.COMPLETED.value
    assert doc.chunk_count == len(chunks_in_db)
    assert len(doc.raw_content_hash) == 64


def test_process_document_pipeline_failure_handling(test_db):
    """Verify background worker pipeline catches errors and marks task/doc FAILED."""
    @contextmanager
    def override_session_scope():
        yield test_db

    doc = _doc(test_db, "bad-001", status=TaskStage.QUEUED.value, chunks=0)
    task = TaskService.create_task(test_db, document_id=doc.id)

    # Invalid source_type to trigger failure
    bad_payload = {
        "source_type": "unknown_source",
        "source_document_id": "bad-001",
        "content": "content",
    }

    with patch("src.rag.workers.tasks.session_scope", override_session_scope):
        with pytest.raises(Exception):
            process_document_pipeline(task_id=task.id, raw_payload=bad_payload)

    test_db.refresh(task)
    assert task.stage == TaskStage.FAILED.value
    assert task.error is not None
    test_db.refresh(doc)
    assert doc.status == TaskStage.FAILED.value


def _queued_task(db, source_id):
    doc = _doc(db, source_id, status=TaskStage.QUEUED.value, chunks=0)
    return doc, TaskService.create_task(db, document_id=doc.id)


def test_completed_task_emits_indexing_completed(test_db):
    """Req 3.5 / Property 7: a task reaching COMPLETED emits indexing.completed with its document and task id."""
    @contextmanager
    def scope():
        yield test_db

    doc, task = _queued_task(test_db, "ok-001")
    payload = {"source_type": "wiki", "source_document_id": "ok-001", "content": "A short page.", "metadata": {}}
    with patch("src.rag.workers.tasks.session_scope", scope), \
         patch("src.rag.workers.tasks.QdrantVectorStore",
               return_value=QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name="t")), \
         patch("src.rag.workers.tasks.webhook_service.emit") as emit:
        process_document_pipeline(task_id=task.id, raw_payload=payload)

    emit.assert_called_once()
    args, kwargs = emit.call_args
    assert args[1:] == (WebhookEventType.INDEXING_COMPLETED, doc.id, TaskStage.COMPLETED)
    assert kwargs["task_id"] == task.id


_PAYLOAD = {"source_type": "wiki", "source_document_id": "x", "content": "A short page.", "metadata": {}}


def test_transient_failure_records_the_reason_and_requeues_without_failing(test_db):
    """Req 3.4 / Property 6: a failure with retries left is recorded, the task goes back to QUEUED (not FAILED), and
    nothing is emitted; the retry backs off 5 * 2**retries seconds."""
    @contextmanager
    def scope():
        yield test_db

    doc, task = _queued_task(test_db, "flaky-001")
    with patch("src.rag.workers.tasks.session_scope", scope), \
         patch("src.rag.workers.tasks.index_document", side_effect=ConnectionError("qdrant down")), \
         patch("src.rag.workers.tasks.webhook_service.emit") as emit, \
         patch.object(process_document_pipeline, "retry", side_effect=RuntimeError("retrying")) as retry:
        with pytest.raises(RuntimeError, match="retrying"):
            process_document_pipeline(task_id=task.id, raw_payload=_PAYLOAD)

    emit.assert_not_called()
    assert retry.call_args.kwargs["countdown"] == 5
    test_db.refresh(task)
    test_db.refresh(doc)
    assert task.stage == doc.status == TaskStage.QUEUED.value
    assert task.error == "qdrant down"
    assert task.status_history[-1] == {**task.status_history[-1], "stage": "queued", "error": "qdrant down"}


def test_last_retry_failing_marks_failed_and_emits_indexing_failed(test_db):
    """Req 3.4 / 3.5: after the 3rd retry fails the task is FAILED with its reason and indexing.failed is emitted."""
    @contextmanager
    def scope():
        yield test_db

    doc, task = _queued_task(test_db, "flaky-002")
    with patch("src.rag.workers.tasks.session_scope", scope), \
         patch("src.rag.workers.tasks.index_document", side_effect=ConnectionError("qdrant down")), \
         patch("src.rag.workers.tasks.webhook_service.emit") as emit:
        process_document_pipeline.push_request(retries=process_document_pipeline.max_retries)
        try:
            with pytest.raises(ConnectionError):
                process_document_pipeline.run(task_id=task.id, raw_payload=_PAYLOAD)
        finally:
            process_document_pipeline.pop_request()

    test_db.refresh(task)
    assert task.stage == TaskStage.FAILED.value and task.error == "qdrant down"
    emit.assert_called_once()
    args, kwargs = emit.call_args
    assert args[1:] == (WebhookEventType.INDEXING_FAILED, doc.id, TaskStage.FAILED)
    assert kwargs["task_id"] == task.id


def test_invalid_document_is_rejected_at_once_without_retrying(test_db):
    """Req 2.4: bad input (unknown source type, schema validation) fails the same way every time: FAILED on the
    first attempt, no retry, indexing.failed emitted."""
    @contextmanager
    def scope():
        yield test_db

    doc, task = _queued_task(test_db, "bad-002")
    bad = {"source_type": "unknown_source", "source_document_id": "bad-002", "content": "x"}
    with patch("src.rag.workers.tasks.session_scope", scope), \
         patch("src.rag.workers.tasks.webhook_service.emit") as emit, \
         patch.object(process_document_pipeline, "retry") as retry:
        with pytest.raises(ValueError):
            process_document_pipeline(task_id=task.id, raw_payload=bad)

    retry.assert_not_called()
    test_db.refresh(task)
    assert task.stage == TaskStage.FAILED.value and "Unsupported source type" in task.error
    args, _ = emit.call_args
    assert args[1:] == (WebhookEventType.INDEXING_FAILED, doc.id, TaskStage.FAILED)


def test_worker_start_creates_a_missing_collection_before_syncing(test_db):
    """A new QDRANT_COLLECTION_NAME has no collection yet; deletes and the sweep would 404 until the first upsert."""
    from src.rag.workers.tasks import sync_stores_on_start

    client = QdrantClient(location=":memory:")
    store = QdrantVectorStore(client=client, collection_name="fresh_collection")

    @contextmanager
    def scope():
        yield test_db

    with patch("src.rag.workers.tasks.session_scope", scope), \
         patch("src.rag.workers.tasks.QdrantVectorStore", return_value=store), \
         patch("src.rag.workers.tasks.document_service.sweep_orphans") as sweep:
        sync_stores_on_start()

    assert client.collection_exists("fresh_collection")
    sweep.assert_called_once_with(test_db, store)


def test_a_job_whose_document_was_deleted_while_queued_is_skipped_quietly(test_db):
    """DELETE removes the document and its task row while the job still waits in the queue (a sync re-submitted it):
    the job finds nothing to do. It must not fail, retry, emit webhooks or log tracebacks."""
    @contextmanager
    def scope():
        yield test_db

    with patch("src.rag.workers.tasks.session_scope", scope),          patch("src.rag.workers.tasks.index_document") as index,          patch("src.rag.workers.tasks.webhook_service.emit") as emit,          patch.object(process_document_pipeline, "retry") as retry,          patch("src.rag.workers.tasks.logger.exception") as logged:
        result = process_document_pipeline.run(task_id="deleted-task-id", raw_payload=_PAYLOAD)

    assert result == {"task_id": "deleted-task-id", "status": "skipped"}
    index.assert_not_called(), emit.assert_not_called(), retry.assert_not_called(), logged.assert_not_called()
