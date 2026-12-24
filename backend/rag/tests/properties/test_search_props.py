"""Properties 15-18: search, through POST /api/v1/search with real hybrid retrieval over in-memory Qdrant.

The embedding model and the cross-encoder are fast deterministic fakes; ranking quality is the eval's job
(tests/search_accuracy), these check the contract.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from qdrant_client import QdrantClient

from src.rag.api.app import app
from src.rag.config.settings import settings as app_settings
from src.rag.models.documents import DocumentMetadata, EmbeddingRecord
from src.rag.models.schemas import ContentModality, SourceType
from src.rag.services.embedding import EmbeddingService
from src.rag.services.retrieval import Reranker
from src.rag.services.vector_store import QdrantVectorStore
from tests.properties._support import FakeEncoder, fresh_store, words

HEADERS = {"X-API-Key": app_settings.API_KEYS[0]}
_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
_client = TestClient(app)  # no lifespan: nothing pre-warms the real models

doc_specs = st.lists(st.tuples(st.sampled_from(SourceType), st.integers(0, 300), st.lists(words, min_size=2, max_size=8),
                               st.sampled_from(ContentModality)), min_size=1, max_size=40)


def _corpus(specs) -> QdrantVectorStore:
    store, encoder = fresh_store(), FakeEncoder()
    for n, (source, day, body, modality) in enumerate(specs):
        text = " ".join(body)
        meta = DocumentMetadata(source_type=source, source_document_id=f"s-{n}", timestamp=_EPOCH + timedelta(days=day))
        store.upsert_document_embeddings(f"doc-{n}", [EmbeddingRecord(
            chunk_id=f"doc-{n}_chunk_0_c0", document_id=f"doc-{n}", vector=encoder.encode([text])[0].tolist(),
            metadata=meta, chunk_text=text, embedded_text=text, modality=modality, chunk_index=0, total_chunks=1,
            embedding_model="fake")])
    return store


def _overlap(query: str, texts: list[str]) -> list[float]:
    q = set(query.split())
    return [len(q & set(t.split())) / (len(q) or 1) for t in texts]


def _search(store: QdrantVectorStore, body: dict):
    with patch("src.rag.services.retrieval.QdrantVectorStore", return_value=store), \
         patch.object(EmbeddingService, "model", new=FakeEncoder()), \
         patch.object(Reranker, "scores", side_effect=_overlap):
        return _client.post("/api/v1/search", json=body, headers=HEADERS)


@given(specs=doc_specs, k=st.integers(1, 150), query=st.lists(words, min_size=1, max_size=4).map(" ".join))
def test_p15_p16_top_k_bound_and_required_fields(specs, k, query):
    """Property 15: at most min(k, 100) results, and every matching document when fewer exist (no filter: all
    match). top_k over 100 is a 422, not silently capped. Property 16: every result has all required fields."""
    response = _search(_corpus(specs), {"query": query, "top_k": k})

    if k > 100:
        assert response.status_code == 422
        return
    results = response.json()["results"]
    assert len(results) == min(k, len(specs))
    for r in results:
        assert all(r.get(f) is not None for f in ("chunk_text", "relevance_score", "document_id", "source_metadata",
                                                  "chunk_index", "total_chunks", "modality"))
        assert 0.0 <= r["relevance_score"] <= 1.0


@given(specs=doc_specs, source=st.one_of(st.none(), st.sampled_from(SourceType)), pick=st.integers(0, 39),
       by_doc=st.booleans(), window=st.one_of(st.none(), st.tuples(st.integers(0, 300), st.integers(0, 300))),
       query=st.lists(words, min_size=1, max_size=4).map(" ".join))
def test_p17_every_result_satisfies_every_filter(specs, source, pick, by_doc, window, query):
    """Property 17: no result breaks the source_type, document_id or date-range filter."""
    filters: dict = {}
    if source:
        filters["source_type"] = source.value
    if by_doc:
        filters["document_id"] = f"doc-{pick % len(specs)}"
    if window:
        lo, hi = sorted(window)
        filters["date_from"] = (_EPOCH + timedelta(days=lo)).isoformat()
        filters["date_to"] = (_EPOCH + timedelta(days=hi)).isoformat()
    body = {"query": query, "top_k": 100, "filters": filters}

    results = _search(_corpus(specs), body).json()["results"]

    expected = {
        f"doc-{n}" for n, (s, day, _, _) in enumerate(specs)
        if (not source or s == source) and (not by_doc or n == pick % len(specs))
        and (not window or sorted(window)[0] <= day <= sorted(window)[1])
    }
    assert {r["document_id"] for r in results} == expected  # nothing outside the filter, nothing inside missing
    for r in results:
        if source:
            assert r["source_metadata"]["source_type"] == source.value


@settings(max_examples=5)
@given(query=st.lists(words, min_size=1, max_size=4).map(" ".join), k=st.integers(1, 100))
def test_p18_unreachable_vector_store_is_503_with_retry_after(query, k):
    """Property 18: any search while Qdrant is unreachable answers 503 with a Retry-After header."""
    down = QdrantVectorStore(client=QdrantClient(url="http://127.0.0.1:9", timeout=1, check_compatibility=False), collection_name="gone")

    response = _search(down, {"query": query, "top_k": k})

    assert response.status_code == 503 and response.headers["Retry-After"]
