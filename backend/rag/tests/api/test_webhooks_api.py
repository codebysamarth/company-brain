"""Webhook subscriber endpoints and lifecycle event emission from the document endpoints (Req 8.1, 8.2, 9.1)."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.api.app import app
from src.rag.config.settings import settings
from src.rag.db.models import Base, DocumentRecord, WebhookSubscriberRecord
from src.rag.db.session import get_db
from src.rag.models.schemas import TaskStage, WebhookEventType

H = {"X-API-Key": settings.API_KEYS[0]}


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _register(client, events=("indexing.completed",), url="https://hooks.example.com/rag"):
    return client.post("/api/v1/webhooks", headers=H, json={"url": url, "event_types": list(events), "secret": "k" * 16})


def test_register_list_delete_webhook(client, db):
    created = _register(client, ["indexing.completed", "indexing.failed"])
    assert created.status_code == 201
    body = created.json()
    assert body["url"] == "https://hooks.example.com/rag"
    assert body["event_types"] == ["indexing.completed", "indexing.failed"]
    assert body["is_healthy"] is True
    assert "secret" not in body

    listed = client.get("/api/v1/webhooks", headers=H)
    assert listed.status_code == 200
    assert [w["subscriber_id"] for w in listed.json()] == [body["subscriber_id"]]

    assert client.delete(f"/api/v1/webhooks/{body['subscriber_id']}", headers=H).status_code == 204
    assert db.query(WebhookSubscriberRecord).count() == 0
    assert client.delete(f"/api/v1/webhooks/{body['subscriber_id']}", headers=H).status_code == 404


@pytest.mark.parametrize("payload", [
    {"url": "https://x.test", "event_types": ["not.an.event"], "secret": "k" * 16},
    {"url": "ftp://x.test", "event_types": ["indexing.completed"], "secret": "k" * 16},
    {"url": "https://x.test", "event_types": [], "secret": "k" * 16},
    {"url": "https://x.test", "event_types": ["indexing.completed"], "secret": ""},
])
def test_invalid_registration_returns_422(client, payload):
    assert client.post("/api/v1/webhooks", headers=H, json=payload).status_code == 422


def test_webhook_endpoints_require_api_key(client):
    assert client.get("/api/v1/webhooks").status_code == 401
    assert client.post("/api/v1/webhooks", json={}).status_code == 401
    assert client.delete("/api/v1/webhooks/x").status_code == 401


def _submit(client, content, source_id="doc-1"):
    with patch("src.rag.api.ingestion.process_document_pipeline.apply_async"):
        return client.post("/api/v1/documents", headers=H, json={
            "source_type": "wiki", "source_document_id": source_id, "content": content, "metadata": {"title": "T"}})


def test_submit_emits_created_then_updated_and_delete_emits_deleted(client):
    with patch("src.rag.services.document_service.webhook_service.emit") as emit:
        assert _submit(client, "First version of the page.").status_code == 202
        assert _submit(client, "Second version of the page.").status_code == 202
        assert _submit(client, "Second version of the page.").status_code == 200  # duplicate: no event
        with patch("src.rag.api.ingestion.QdrantVectorStore"):
            # still queued (no worker ran), so not busy: delete is allowed
            assert client.delete("/api/v1/documents/wiki/doc-1", headers=H).status_code == 200

    events = [c.args[1] for c in emit.call_args_list]
    assert events == [WebhookEventType.DOCUMENT_CREATED, WebhookEventType.DOCUMENT_UPDATED,
                      WebhookEventType.DOCUMENT_DELETED]
    assert all(c.args[2] for c in emit.call_args_list)  # document id on every event


def test_get_document_metadata(client, db):
    doc = DocumentRecord(source_type="wiki", source_document_id="w-1", title="Runbook", raw_content_hash="h" * 64,
                         status=TaskStage.COMPLETED.value, chunk_count=3)
    db.add(doc)
    db.commit()

    r = client.get(f"/api/v1/documents/{doc.id}", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert (body["document_id"], body["source_type"], body["source_document_id"], body["title"], body["status"],
            body["chunk_count"]) == (doc.id, "wiki", "w-1", "Runbook", "completed", 3)
    assert body["created_at"] and body["updated_at"]

    assert client.get("/api/v1/documents/missing", headers=H).status_code == 404
    assert client.get(f"/api/v1/documents/{doc.id}").status_code == 401
