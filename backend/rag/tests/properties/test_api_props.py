"""Properties 23-25: the ingestion API contract (validation, 202 response, API-key enforcement)."""
import uuid
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from src.rag.api.app import app
from src.rag.config.settings import settings
from src.rag.db.models import TaskRecord
from src.rag.db.session import get_db
from src.rag.models.schemas import SourceType
from tests.properties._support import fresh_db, ids, words

HEADERS = {"X-API-Key": settings.API_KEYS[0]}
_DISPATCH = "src.rag.api.ingestion.process_document_pipeline.apply_async"
_client = TestClient(app)  # no lifespan: nothing pre-warms the real models

valid = st.fixed_dictionaries(
    {"source_type": st.sampled_from([s.value for s in SourceType]), "source_document_id": ids,
     "content": st.lists(words, min_size=1, max_size=30).map(" ".join)},
    optional={"title": words, "author": words, "metadata": st.just({"priority": "high"})},
)
_REQUIRED = ["source_type", "source_document_id", "content"]


@contextmanager
def _api():
    with fresh_db() as db, patch(_DISPATCH) as dispatch:
        app.dependency_overrides[get_db] = lambda: db
        try:
            yield db, dispatch
        finally:
            app.dependency_overrides.pop(get_db, None)


def _break(payload: dict, how: str, junk: int) -> dict:
    bad = dict(payload)
    if how == "missing":
        bad.pop(_REQUIRED[junk % 3])
    elif how == "blank_content":
        bad["content"] = " \n\t" * (junk % 3)
    elif how == "blank_id":
        bad["source_document_id"] = ""
    elif how == "unknown_source":
        bad["source_type"] = f"fax{junk}"
    elif how == "content_type":
        bad["content"] = [junk] if junk % 2 else {"text": junk}
    elif how == "metadata_type":
        bad["metadata"] = f"not-a-dict-{junk}"
    return bad


@given(payload=valid, how=st.sampled_from(["missing", "blank_content", "blank_id", "unknown_source", "content_type",
                                           "metadata_type"]), junk=st.integers(0, 1000))
def test_p23_invalid_payloads_are_422_and_nothing_is_queued(payload, how, junk):
    """Property 23: missing fields, wrong types and empty content are a 422; no task row, nothing dispatched."""
    with _api() as (db, dispatch):
        response = _client.post("/api/v1/documents", json=_break(payload, how, junk), headers=HEADERS)

        assert response.status_code == 422
        dispatch.assert_not_called()
        assert db.query(TaskRecord).count() == 0


@given(payload=valid)
def test_p24_valid_submission_is_202_with_a_task_reference(payload):
    """Property 24: 202 with a UUID task_id and a status_url naming that task's status endpoint."""
    with _api() as (db, dispatch):
        response = _client.post("/api/v1/documents", json=payload, headers=HEADERS)

        assert response.status_code == 202
        body = response.json()
        assert str(uuid.UUID(body["task_id"])) == body["task_id"]
        assert body["status_url"] == f"/api/v1/tasks/{body['task_id']}"
        assert _client.get(body["status_url"], headers=HEADERS).status_code == 200
        dispatch.assert_called_once()
        assert dispatch.call_args.kwargs["queue"] == ("high_priority" if payload.get("metadata") else "default")


bad_keys = st.one_of(st.none(), st.just(""), st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1,
                                                     max_size=40).filter(lambda k: k not in settings.API_KEYS))
endpoints = st.sampled_from([
    ("post", "/api/v1/documents", {"source_type": "wiki", "source_document_id": "x", "content": "hello"}),
    ("post", "/api/v1/search", {"query": "hello"}),
    ("get", "/api/v1/tasks/some-task", None),
    ("get", "/api/v1/documents/some-doc", None),
    ("delete", "/api/v1/documents/wiki/x", None),
    ("post", "/api/v1/webhooks", {"url": "https://h.test", "event_types": ["indexing.completed"], "secret": "s"}),
])


@given(key=bad_keys, endpoint=endpoints)
def test_p25_requests_without_a_valid_key_are_401_and_not_processed(key, endpoint):
    """Property 25: missing, empty or unknown X-API-Key is a 401, and the request does no work."""
    method, path, body = endpoint
    headers = {} if key is None else {"X-API-Key": key}
    with _api() as (db, dispatch), patch("src.rag.api.search.retrieval.search") as search:
        response = _client.request(method, path, json=body, headers=headers)

        assert response.status_code == 401
        dispatch.assert_not_called()
        search.assert_not_called()
        assert db.query(TaskRecord).count() == 0
