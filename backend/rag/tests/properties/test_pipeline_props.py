"""Properties 5-7, 14 and 22: the worker pipeline, re-ingestion and document uniqueness.

The real Celery task runs through `apply()` (eager), so `self.retry` re-runs it inline with retries + 1. Only the
embedding model is faked (speed); extraction, chunking, Postgres (SQLite) and Qdrant (in memory) are real.
"""
from contextlib import contextmanager
from unittest.mock import patch

from hypothesis import given, settings
from hypothesis import strategies as st

from src.rag.db.models import DocumentRecord
from src.rag.models.documents import DocumentMetadata
from src.rag.models.schemas import SourceType, TaskStage, WebhookEventType
from src.rag.services import indexing
from src.rag.services.chunking import ParentChildChunker
from src.rag.services.document_service import register_document
from src.rag.services.embedding import EmbeddingService
from src.rag.services.extraction import SourceExtractor
from src.rag.services.task_service import TaskService
from src.rag.services.transformation import TransformationService
from src.rag.services.vector_store import QdrantVectorStore
from src.rag.workers.tasks import process_document_pipeline
from tests.properties._support import FakeEncoder, fresh_db, fresh_store, ids, words

S = TaskStage
_RUN = [S.EXTRACTING, S.TRANSFORMING, S.CHUNKING, S.EMBEDDING, S.INDEXING]
# The call each stage makes; failing it fails the task at that stage.
_STAGE_CALL = {
    S.EXTRACTING: (SourceExtractor, "extract"),
    S.TRANSFORMING: (TransformationService, "normalize_document"),
    S.CHUNKING: (ParentChildChunker, "chunk_document"),
    S.EMBEDDING: (EmbeddingService, "embed_children"),
    S.INDEXING: (QdrantVectorStore, "upsert_document_embeddings"),
}


def _flaky(owner, name, failures: int):
    """`owner.name` raising a transient ConnectionError on its first `failures` calls. A plain function works for
    both kinds patched here: unbound via the class (the classmethod `extract`), bound via an instance (the rest)."""
    real, calls = getattr(owner, name), []

    def wrapper(*args, **kwargs):
        calls.append(1)
        if len(calls) <= failures:
            raise ConnectionError(f"{name} unavailable")
        return real(*args, **kwargs)

    return wrapper, calls


@settings(max_examples=15)
@given(stage=st.sampled_from(_RUN), failures=st.integers(0, 5), body=st.lists(words, min_size=5, max_size=60))
def test_p5_p6_p7_retry_count_ordered_history_and_terminal_event(stage, failures, body):
    """Property 6: a transient failure at any stage is retried exactly 3 times (4 attempts) before FAILED, with the
    reason recorded. Property 5: the history is the ordered stage sequence of every attempt, ending in completed or
    at the failing stage. Property 7: exactly one terminal webhook event, with the task id."""
    payload = {"source_type": "wiki", "source_document_id": "p-1", "content": " ".join(body) + "."}
    with fresh_db() as db:
        doc, _ = register_document(db, SourceType.WIKI, "p-1", None, "hash-p-1")
        task = TaskService.create_task(db, document_id=doc.id)

        @contextmanager
        def scope():
            yield db

        owner, name = _STAGE_CALL[stage]
        flaky, calls = _flaky(owner, name, failures)
        with patch("src.rag.workers.tasks.session_scope", scope), \
             patch("src.rag.workers.tasks.QdrantVectorStore", return_value=fresh_store()), \
             patch.object(EmbeddingService, "model", new=FakeEncoder()), \
             patch.object(owner, name, flaky), \
             patch("src.rag.workers.tasks.webhook_service.emit") as emit:
            process_document_pipeline.apply(kwargs={"task_id": task.id, "raw_payload": payload})

        db.refresh(task)
        attempts = min(failures + 1, 4)
        assert len(calls) == attempts
        upto = _RUN[: _RUN.index(stage) + 1]
        expected = [S.QUEUED]
        for attempt in range(1, attempts + 1):
            if attempt <= failures:
                expected += upto + [S.QUEUED if attempt < 4 else S.FAILED]
            else:
                expected += _RUN + [S.COMPLETED]
        assert [h["stage"] for h in task.status_history] == [s.value for s in expected]
        succeeded = failures <= 3
        assert task.stage == (S.COMPLETED if succeeded else S.FAILED).value
        if not succeeded:
            assert task.error == f"{name} unavailable"
        emit.assert_called_once()
        args, kwargs = emit.call_args
        event = WebhookEventType.INDEXING_COMPLETED if succeeded else WebhookEventType.INDEXING_FAILED
        assert args[1:] == (event, doc.id, S.COMPLETED if succeeded else S.FAILED) and kwargs["task_id"] == task.id


@given(first=st.lists(words, min_size=3, max_size=300), second=st.lists(words, min_size=3, max_size=300))
def test_p14_reingestion_leaves_only_the_latest_points(first, second):
    """Property 14: after re-ingesting a document with different content, its points are exactly the new ones."""
    meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="r-1", title="Doc")
    store = fresh_store()
    with fresh_db() as db, patch.object(EmbeddingService, "model", new=FakeEncoder()):
        doc, _ = register_document(db, SourceType.WIKI, "r-1", None, "h1")
        for text in (" ".join(first) + ".", " ".join(second) + " final."):
            task = TaskService.create_task(db, document_id=doc.id)
            latest = indexing.index_document(db, store, task.id, text, meta)

        points = store.document_records(doc.id)
        assert sorted(p.chunk_id for p in points) == sorted(e.chunk_id for e in latest.embeddings)
        assert {p.embedded_text for p in points} == {e.embedded_text for e in latest.embeddings}


@given(source=st.sampled_from(SourceType), source_id=ids, versions=st.lists(words, min_size=2, max_size=5, unique=True))
def test_p22_same_source_key_is_one_row_updated_in_place(source, source_id, versions):
    """Property 22: every submission of one (source_type, source_document_id) updates the same row."""
    with fresh_db() as db:
        rows = [register_document(db, source, source_id, None, f"hash-{v}")[0].id for v in versions]

        assert len(set(rows)) == 1
        assert db.query(DocumentRecord).count() == 1
        assert db.get(DocumentRecord, rows[0]).raw_content_hash == f"hash-{versions[-1]}"
