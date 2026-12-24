"""TDD Unit and integration tests for Ingestion API and ETL Celery task (Sprint 5)."""
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.rag.api.app import app
from src.rag.config.settings import settings
from src.rag.db.models import Base, ChunkDBRecord, DocumentRecord, TaskRecord
from src.rag.db.session import get_db
from src.rag.models.schemas import SourceType, TaskStage


from sqlalchemy.pool import StaticPool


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


@pytest.fixture
def client(test_db):
    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def valid_headers():
    return {"X-API-Key": settings.API_KEYS[0]}


def test_auth_missing_api_key_returns_401(client):
    response = client.post("/api/v1/documents", json={})
    assert response.status_code == 401
    assert "detail" in response.json()


def test_auth_invalid_api_key_returns_401(client):
    response = client.post(
        "/api/v1/documents",
        headers={"X-API-Key": "invalid-key-xyz"},
        json={},
    )
    assert response.status_code == 401


def test_payload_too_large_returns_413(client, valid_headers):
    # Send request with oversized Content-Length header
    headers = {**valid_headers, "Content-Length": str(settings.MAX_PAYLOAD_SIZE_BYTES + 1024)}
    response = client.post(
        "/api/v1/documents",
        headers=headers,
        json={"dummy": "content"},
    )
    assert response.status_code == 413
    assert "Payload Too Large" in response.text or "too large" in response.text.lower()


def _limited_app(limit: int) -> TestClient:
    from fastapi import FastAPI, Request
    from src.rag.api.auth import PayloadSizeLimitMiddleware

    small = FastAPI()
    small.add_middleware(PayloadSizeLimitMiddleware, max_payload_bytes=limit)

    @small.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"received": len(await request.body())}

    return TestClient(small)


def test_chunked_body_without_content_length_over_the_limit_returns_413():
    """Req 11.5: a chunked upload carries no Content-Length; the limit must hold on the bytes actually received."""
    def body():
        for _ in range(10):
            yield b"x" * 64

    response = _limited_app(limit=100).post("/echo", content=body())

    assert response.status_code == 413


def test_chunked_body_within_the_limit_passes():
    response = _limited_app(limit=1000).post("/echo", content=iter([b"x" * 64, b"y" * 64]))

    assert response.status_code == 200 and response.json() == {"received": 128}


def test_submit_document_success(client, valid_headers, test_db):
    payload = {
        "source_type": "email",
        "source_document_id": "email-sprint5-001",
        "content": "<p>Meeting notes regarding Q3 engineering deliverables.</p>",
        "metadata": {"author": "alice@company.com", "title": "Q3 Notes"},
    }

    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async") as mock_apply:
        response = client.post("/api/v1/documents", headers=valid_headers, json=payload)

    assert response.status_code == 202
    data = response.json()
    assert "task_id" in data
    assert data["status_url"] == f"/api/v1/tasks/{data['task_id']}"

    # Assert Celery task dispatch
    assert mock_apply.called
    kwargs = mock_apply.call_args.kwargs
    assert kwargs["queue"] == "default"
    assert kwargs["kwargs"]["task_id"] == data["task_id"]

    # Assert DB records created
    doc = test_db.query(DocumentRecord).filter_by(source_document_id="email-sprint5-001").first()
    assert doc is not None
    assert doc.status == "queued"

    task = test_db.query(TaskRecord).filter_by(id=data["task_id"]).first()
    assert task is not None
    assert task.stage == TaskStage.QUEUED.value


def test_submit_document_priority_queue(client, valid_headers):
    payload = {
        "source_type": "email",
        "source_document_id": "email-priority-001",
        "content": "Urgent security patch notice",
        "metadata": {"priority": "high"},
    }

    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async") as mock_apply:
        response = client.post("/api/v1/documents", headers=valid_headers, json=payload)

    assert response.status_code == 202
    assert mock_apply.called
    assert mock_apply.call_args.kwargs["queue"] == "high_priority"


def test_submit_document_deduplication(client, valid_headers, test_db):
    payload = {
        "source_type": "wiki",
        "source_document_id": "wiki-dedup-001",
        "content": "Initial wiki article.",
        "metadata": {"title": "Wiki v1"},
    }

    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async"):
        r1 = client.post("/api/v1/documents", headers=valid_headers, json=payload)
        assert r1.status_code == 202
        doc_count_1 = test_db.query(DocumentRecord).count()

        # Re-submit with same (source_type, source_document_id)
        payload["content"] = "Updated wiki article."
        r2 = client.post("/api/v1/documents", headers=valid_headers, json=payload)
        assert r2.status_code == 202
        doc_count_2 = test_db.query(DocumentRecord).count()

    # Document record count should remain 1 (re-ingestion updates existing record)
    assert doc_count_1 == doc_count_2 == 1


def _submit(client, headers, source_type, source_id, content):
    return client.post("/api/v1/documents", headers=headers, json={
        "source_type": source_type, "source_document_id": source_id, "content": content,
    })


@pytest.mark.parametrize("second_type, second_id, second_content", [
    ("email", "email-copy-002", "Quarterly roadmap review notes."),   # new id, same text
    ("wiki", "wiki-copy-001", "Quarterly roadmap review notes."),     # other source type, same text
    ("email", "email-orig-001", "Quarterly roadmap review notes."),   # same id, unchanged text
    ("email", "email-copy-003", "\n  Quarterly roadmap review notes.  \n\n"),  # whitespace only differs
])
def test_submit_duplicate_content_returns_200_and_queues_nothing(
    client, valid_headers, test_db, second_type, second_id, second_content
):
    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async") as mock_apply:
        first = _submit(client, valid_headers, "email", "email-orig-001", "Quarterly roadmap review notes.")
        second = _submit(client, valid_headers, second_type, second_id, second_content)

    assert first.status_code == 202
    assert second.status_code == 200
    original = test_db.query(DocumentRecord).one()  # nothing new inserted
    assert second.json() == {
        "status": "duplicate",
        "document_id": original.id,
        "duplicate_of": "email:email-orig-001",
    }
    assert mock_apply.call_count == 1
    assert test_db.query(TaskRecord).count() == 1


def test_submit_duplicate_race_is_caught_by_unique_index(client, valid_headers, test_db):
    """Two identical submits that both miss the lookup: the DB index decides, the loser gets 200 duplicate."""
    from src.rag.services import document_service

    real_find = document_service._find_by_hash
    calls = []

    def miss_first_lookup(db, content_hash):
        calls.append(content_hash)
        return None if len(calls) == 1 else real_find(db, content_hash)

    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async"):
        assert _submit(client, valid_headers, "email", "race-a", "Same racing text.").status_code == 202
        with patch.object(document_service, "_find_by_hash", side_effect=miss_first_lookup):
            second = _submit(client, valid_headers, "email", "race-b", "Same racing text.")

    assert second.status_code == 200
    assert second.json()["duplicate_of"] == "email:race-a"
    assert test_db.query(DocumentRecord).count() == 1


def test_get_task_status_success(client, valid_headers, test_db):
    # Pre-create task
    task = TaskRecord(
        stage=TaskStage.PROCESSING.value if hasattr(TaskStage, "PROCESSING") else "extracting",
        status_history=[{"stage": "queued", "timestamp": "2026-10-05T00:00:00Z", "error": None}],
    )
    test_db.add(task)
    test_db.commit()

    response = client.get(f"/api/v1/tasks/{task.id}", headers=valid_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == task.id
    assert "stage" in data
    assert data["status_url"] == f"/api/v1/tasks/{task.id}"


@pytest.mark.parametrize("stage, status", [
    ("queued", "queued"), ("extracting", "processing"), ("indexing", "processing"),
    ("completed", "completed"), ("failed", "failed"),
])
def test_task_status_is_coarse_and_stage_is_the_step(client, valid_headers, test_db, stage, status):
    """Design doc TaskStatusResponse: status is queued|processing|completed|failed, stage is the pipeline step."""
    task = TaskRecord(stage=stage, status_history=[])
    test_db.add(task)
    test_db.commit()

    data = client.get(f"/api/v1/tasks/{task.id}", headers=valid_headers).json()

    assert (data["status"], data["stage"]) == (status, stage)


def test_get_task_status_not_found(client, valid_headers):
    response = client.get("/api/v1/tasks/non-existent-task-id", headers=valid_headers)
    assert response.status_code == 404



# ---------------------------------------------------------------- delete + Postgres/Qdrant sync
from qdrant_client import QdrantClient  # noqa: E402

from src.rag.models.documents import DocumentMetadata, EmbeddingRecord  # noqa: E402
from src.rag.services.document_service import sweep_orphans  # noqa: E402
from src.rag.services.vector_store import QdrantVectorStore  # noqa: E402


@pytest.fixture
def store():
    s = QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name="test_sync")
    s.init_collection()
    return s


def _index(store, key, n=2):
    """Write n points whose payload document_id is `key`."""
    meta = DocumentMetadata(source_type=SourceType.EMAIL, source_document_id=key)
    store.upsert_document_embeddings(key, [
        EmbeddingRecord(chunk_id=f"{key}_chunk_{i}_c0", document_id=key, vector=[1.0] + [0.0] * 383,
                        chunk_text="parent", embedded_text="child", metadata=meta, chunk_index=i, total_chunks=n, embedding_model="test-model")
        for i in range(n)
    ])


def _doc(db, source_id, status="completed", chunks=2, source_type="email"):
    doc = DocumentRecord(source_type=source_type, source_document_id=source_id, raw_content_hash=f"hash-{source_type}-{source_id}",
                         status=status, chunk_count=chunks)
    db.add(doc)
    db.flush()
    for i in range(chunks):
        db.add(ChunkDBRecord(document_id=doc.id, chunk_index=i, total_chunks=chunks, char_offset=0,
                             token_count=3, modality="text", text=f"chunk {i}"))
    db.add(TaskRecord(document_id=doc.id, stage=status, status_history=[]))
    db.commit()
    return doc


def test_delete_document_removes_postgres_and_qdrant_together(client, valid_headers, test_db, store):
    a, b = _doc(test_db, "email-a"), _doc(test_db, "email-b")
    _index(store, a.id)
    _index(store, b.id)
    a_id = a.id

    with patch("src.rag.api.ingestion.QdrantVectorStore", return_value=store):
        r = client.delete("/api/v1/documents/email/email-a", headers=valid_headers)

    assert r.status_code == 200
    assert r.json() == {"status": "deleted", "document_id": a_id, "source": "email:email-a",
                        "chunks_deleted": 2, "points_deleted": 2}
    test_db.expire_all()
    assert test_db.query(DocumentRecord).filter_by(id=a_id).first() is None
    assert test_db.query(ChunkDBRecord).filter_by(document_id=a_id).count() == 0
    assert test_db.query(TaskRecord).filter_by(document_id=a_id).count() == 0
    assert store.document_ids() == {b.id}  # the other document is untouched


def test_delete_source_id_containing_slash(client, valid_headers, test_db, store):
    _doc(test_db, "space/folder/page.md", source_type="wiki")
    with patch("src.rag.api.ingestion.QdrantVectorStore", return_value=store):
        r = client.delete("/api/v1/documents/wiki/space/folder/page.md", headers=valid_headers)
    assert r.status_code == 200 and r.json()["source"] == "wiki:space/folder/page.md"


def test_delete_unknown_document_404_and_requires_key(client, valid_headers):
    assert client.delete("/api/v1/documents/email/nope", headers=valid_headers).status_code == 404
    assert client.delete("/api/v1/documents/email/nope").status_code == 401
    assert client.delete("/api/v1/documents/fax/nope", headers=valid_headers).status_code == 422


def test_delete_while_pipeline_running_409_changes_nothing(client, valid_headers, test_db, store):
    doc = _doc(test_db, "email-busy", status=TaskStage.CHUNKING.value)
    _index(store, doc.id)
    with patch("src.rag.api.ingestion.QdrantVectorStore", return_value=store):
        r = client.delete("/api/v1/documents/email/email-busy", headers=valid_headers)
    assert r.status_code == 409
    assert test_db.query(DocumentRecord).count() == 1
    assert store.document_ids() == {doc.id}


def test_delete_while_worker_extracting_409(client, valid_headers, test_db, store):
    from src.rag.services.task_service import TaskService

    doc = _doc(test_db, "email-early", status=TaskStage.QUEUED.value, chunks=0)
    task = TaskService.create_task(test_db, document_id=doc.id)
    TaskService.update_stage(test_db, task.id, TaskStage.EXTRACTING)  # the worker has picked it up

    with patch("src.rag.api.ingestion.QdrantVectorStore", return_value=store):
        r = client.delete("/api/v1/documents/email/email-early", headers=valid_headers)

    assert r.status_code == 409  # doc.status used to stay "queued" until chunking, so this deleted under the worker
    assert test_db.query(DocumentRecord).count() == 1


def test_delete_with_qdrant_down_503_keeps_postgres_row(client, valid_headers, test_db):
    _doc(test_db, "email-keep")
    down = QdrantVectorStore(client=QdrantClient(host="127.0.0.1", port=1, timeout=1), collection_name="test_sync")
    with patch("src.rag.api.ingestion.QdrantVectorStore", return_value=down):
        r = client.delete("/api/v1/documents/email/email-keep", headers=valid_headers)
    assert r.status_code == 503
    assert r.headers["retry-after"] == "30"
    assert test_db.query(DocumentRecord).count() == 1  # Qdrant goes first, so Postgres is untouched


def test_sweep_makes_qdrant_follow_postgres(test_db, store):
    kept = _doc(test_db, "email-kept")
    legacy = _doc(test_db, "wiki-legacy", source_type="wiki")     # old visualizer: points keyed by source id
    no_vectors = _doc(test_db, "email-novec")                     # completed but nothing in Qdrant
    _doc(test_db, "shared", source_type="email")
    _doc(test_db, "shared", source_type="wiki")                   # two rows share a source id
    _index(store, kept.id)
    _index(store, "wiki-legacy")
    _index(store, "deleted-in-psql-uuid")                          # row deleted by hand in SQL
    _index(store, "shared")

    report = sweep_orphans(test_db, store)

    assert report.deleted == ["deleted-in-psql-uuid"]
    assert report.rekeyed == ["wiki-legacy"]
    assert report.ambiguous == ["shared"]
    assert "email:email-novec" in report.missing_vectors and "email:email-kept" not in report.missing_vectors
    assert store.document_ids() == {kept.id, legacy.id, "shared"}
    assert sweep_orphans(test_db, store).deleted == []  # idempotent


def test_visualizer_keys_points_by_postgres_id(client, test_db, store):
    from contextlib import contextmanager

    @contextmanager
    def scope():
        yield test_db
        test_db.commit()

    with patch("src.rag.api.visualizer.QdrantVectorStore", return_value=store), \
         patch("src.rag.db.session.session_scope", scope):
        r = client.post("/api/v1/visualize/process", json={"content": "Visualizer keying check text.", "source_document_id": "vis-1"})

    assert r.status_code == 200 and r.json()["qdrant"]["stored"] is True
    doc = test_db.query(DocumentRecord).filter_by(source_document_id="vis-1").one()
    assert store.document_ids() == {doc.id}


def _visualize(client, test_db, store, **body):
    from contextlib import contextmanager

    @contextmanager
    def scope():
        yield test_db
        test_db.commit()

    with patch("src.rag.api.visualizer.QdrantVectorStore", return_value=store), \
         patch("src.rag.db.session.session_scope", scope):
        return client.post("/api/v1/visualize/process", json=body)


def test_visualizer_same_source_id_in_two_source_types_keeps_both(client, test_db, store):
    _visualize(client, test_db, store, content="Wiki page about VPN rotation.", source_type="wiki", source_document_id="vis-shared")
    _visualize(client, test_db, store, content="Email about payroll dates.", source_type="email", source_document_id="vis-shared")

    ids = {d.id for d in test_db.query(DocumentRecord).filter_by(source_document_id="vis-shared")}
    assert len(ids) == 2
    assert store.document_ids() == ids  # chunk ids used to be "vis-shared_chunk_0" for both, so one overwrote the other


def test_visualizer_qdrant_down_leaves_document_failed(client, test_db):
    down = QdrantVectorStore(client=QdrantClient(host="127.0.0.1", port=1, timeout=1), collection_name="test_sync")
    r = _visualize(client, test_db, down, content="Qdrant outage check text.", source_document_id="vis-down")

    assert r.status_code == 200 and r.json()["qdrant"]["stored"] is False
    assert r.json()["chunks"]  # the preview still renders
    test_db.expire_all()
    doc = test_db.query(DocumentRecord).filter_by(source_document_id="vis-down").one()
    assert doc.status == TaskStage.FAILED.value  # retryable, not stuck mid-pipeline
    assert [t.stage for t in doc.tasks] == [TaskStage.FAILED.value]  # visualizer runs are tasks too


@pytest.mark.parametrize("bad", [
    {"content": ""},
    {"content": "   \n\t "},
    {"source_document_id": ""},
])
def test_empty_content_or_id_is_rejected_with_422_and_nothing_queued(client, valid_headers, test_db, bad):
    """Property 23: empty content is a schema failure (422), and no task is enqueued."""
    payload = {"source_type": "wiki", "source_document_id": "p-1", "content": "Real text.", **bad}
    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async") as mock_apply:
        response = client.post("/api/v1/documents", headers=valid_headers, json=payload)
    assert response.status_code == 422
    mock_apply.assert_not_called()
    assert test_db.query(TaskRecord).count() == 0


def test_visualizer_shows_each_image_with_the_text_read_from_it(client, test_db, store):
    """The dashboard's image card renders what OCR read, next to the caption and alt text."""
    def read(refs):
        return [r.model_copy(update={"ocr_text": "Badge office closes at 6 PM"}) for r in refs]

    content = '# Office notice\n\nThe building opens at 9.\n\n![front desk sign](https://img.test/sign.png "badge sign")'
    with patch("src.rag.services.indexing.image_analysis.analyze", side_effect=read):
        r = _visualize(client, test_db, store, content=content, source_document_id="vis-img", store_in_qdrant=False)

    doc = r.json()["document"]
    assert doc["images"] == [{
        "url": "https://img.test/sign.png", "alt_text": "front desk sign", "caption": "badge sign",
        "ocr_text": "Badge office closes at 6 PM",
    }]
    assert "Office notice" in doc["sections"]


def test_webhook_sink_keeps_each_delivery_byte_for_byte(client):
    """The demo receiver returns the exact body and signature, so the browser can check the HMAC itself."""
    client.delete("/api/v1/visualize/webhook-sink")
    body = '{"event_type": "indexing.completed", "document_id": "d-1"}'
    headers = {"Content-Type": "application/json", "X-Webhook-Signature": "abc123", "X-Event-Type": "indexing.completed"}

    assert client.post("/api/v1/visualize/webhook-sink", content=body, headers=headers).status_code == 200
    got = client.get("/api/v1/visualize/webhook-sink").json()

    assert len(got) == 1
    assert got[0]["body"] == body and got[0]["signature"] == "abc123" and got[0]["event_type"] == "indexing.completed"
    client.delete("/api/v1/visualize/webhook-sink")
    assert client.get("/api/v1/visualize/webhook-sink").json() == []


def test_queue_down_at_submit_is_a_503_and_the_document_can_be_resent(client, valid_headers, test_db):
    """Chaos test: with Redis down the row was left `queued` with nothing queued, and every re-send was a duplicate."""
    from kombu.exceptions import OperationalError

    payload = {"source_type": "wiki", "source_document_id": "w-broker", "content": "Sent while the broker was down."}
    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async", side_effect=OperationalError("refused")):
        down = client.post("/api/v1/documents", headers=valid_headers, json=payload)

    assert down.status_code == 503 and down.headers["retry-after"] == "30"
    assert test_db.query(DocumentRecord).filter_by(source_document_id="w-broker").one().status == "failed"

    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async") as dispatch:
        again = client.post("/api/v1/documents", headers=valid_headers, json=payload)
    assert again.status_code == 202 and dispatch.called
