"""TDD tests for POST /api/v1/search (Sprint 6)."""
import math
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from src.rag.api.app import app
from src.rag.config.settings import settings
from src.rag.models.documents import DocumentMetadata, EmbeddingRecord
from src.rag.models.schemas import ContentModality, SourceType
from src.rag.services.vector_store import QdrantVectorStore

HEADERS = {"X-API-Key": settings.API_KEYS[0]}


def _unit_vector(seed: float) -> list[float]:
    raw = [seed + i * 0.001 for i in range(384)]
    norm = math.sqrt(sum(v * v for v in raw))
    return [v / norm for v in raw]


def _record(doc_id: str, text: str, seed: float, source: SourceType, ts: datetime,
            modality: ContentModality = ContentModality.TEXT) -> EmbeddingRecord:
    return EmbeddingRecord(
        chunk_id=f"{doc_id}_chunk_0",
        document_id=doc_id,
        vector=_unit_vector(seed),
        metadata=DocumentMetadata(
            source_type=source,
            source_document_id=doc_id,
            timestamp=ts,
        ),
        chunk_text=text,
        embedded_text=text,
        modality=modality,
        chunk_index=0,
        total_chunks=1,
        embedding_model="test-model",
    )


@pytest.fixture
def store():
    s = QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name="search_test")
    s.init_collection()
    s.upsert_document_embeddings("d-wiki", [_record("d-wiki", "Wiki on deploys.", 0.1, SourceType.WIKI, datetime(2026, 1, 1, tzinfo=timezone.utc))])
    s.upsert_document_embeddings("d-mail", [_record("d-mail", "Email on budget.", 0.5, SourceType.EMAIL, datetime(2026, 6, 1, tzinfo=timezone.utc))])
    s.upsert_document_embeddings("d-tick", [_record("d-tick", "Ticket on outage.", 0.9, SourceType.TICKETING, datetime(2026, 9, 1, tzinfo=timezone.utc),
                                                     ContentModality.IMAGE_DERIVED)])
    return s


def _pass_through_reranker() -> MagicMock:
    """Keeps Qdrant's order, so these tests check the endpoint; tests/services/test_retrieval.py covers reranking."""
    reranker = MagicMock()
    reranker.scores.side_effect = lambda query, texts: [1.0 - i / 100 for i in range(len(texts))]
    return reranker


def _patched_retrieval(store):
    embedder = MagicMock()
    embedder.embed_query.return_value = _unit_vector(0.5)  # closest to d-mail
    return (
        patch("src.rag.services.retrieval.QdrantVectorStore", return_value=store),
        patch("src.rag.services.retrieval.EmbeddingService", return_value=embedder),
        patch("src.rag.services.retrieval.Reranker", return_value=_pass_through_reranker()),
    )


@pytest.fixture
def client(store):
    p_store, p_embedder, p_reranker = _patched_retrieval(store)
    with p_store, p_embedder, p_reranker, TestClient(app) as c:
        yield c


def _search(client, **body):
    return client.post("/api/v1/search", json={"query": "q", **body}, headers=HEADERS)


def _filtered(client, **filters) -> list[str]:
    return [r["document_id"] for r in _search(client, filters=filters).json()["results"]]


def test_search_ranks_and_returns_all_fields(client):
    resp = _search(client)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_count"] == 3
    top = data["results"][0]
    assert top["document_id"] == "d-mail"
    assert top["chunk_text"] == "Email on budget."
    assert {"relevance_score", "source_metadata", "chunk_index", "total_chunks", "modality"} <= top.keys()
    scores = [r["relevance_score"] for r in data["results"]]
    assert scores == sorted(scores, reverse=True)


def test_search_result_does_not_duplicate_chunk_text(client):
    top = _search(client).json()["results"][0]
    assert "chunk_text" not in top["source_metadata"]["extra"]
    assert "embedded_text" not in top["source_metadata"]


def test_search_source_type_filter(client):
    assert _filtered(client, source_type="wiki") == ["d-wiki"]


def test_search_document_id_filter(client):
    assert _filtered(client, document_id="d-tick") == ["d-tick"]


def test_search_modality_filter(client):
    assert _filtered(client, modality="image_derived") == ["d-tick"]


def test_search_date_range_filter(client):
    assert _filtered(client, date_from="2026-05-01T00:00:00Z", date_to="2026-07-01T00:00:00Z") == ["d-mail"]


def test_search_accepts_context_without_changing_results(client):
    """Team 1-B sends a workflow summary with every query; it is accepted but not used for ranking."""
    plain = _search(client).json()
    assert _search(client, context="The user is triaging last week's outage. " * 40).json() == plain


def test_search_top_k_caps_results(client):
    assert len(_search(client, top_k=2).json()["results"]) == 2


@pytest.mark.parametrize("body", [
    {"top_k": 0}, {"top_k": 101}, {"query": ""}, {"query": " \t "},
    {"filters": {"source_type": "fax"}},
    {"filters": {"source": "wiki"}},  # unknown filter: 422, never silently unfiltered
    {"source_type": "wiki"},          # the old flat shape
    {"context": "x" * 4001},
])
def test_search_rejects_invalid_input(client, body):
    assert _search(client, **body).status_code == 422


def test_search_requires_valid_api_key(client):
    assert client.post("/api/v1/search", json={"query": "q"}).status_code == 401
    assert client.post("/api/v1/search", json={"query": "q"}, headers={"X-API-Key": "nope"}).status_code == 401


def test_search_returns_503_when_qdrant_unreachable():
    dead = QdrantVectorStore(client=QdrantClient(host="127.0.0.1", port=1, timeout=1), collection_name="x")
    p_store, p_embedder, p_reranker = _patched_retrieval(dead)
    with p_store, p_embedder, p_reranker, TestClient(app) as c:
        resp = _search(c)
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "30"


def test_search_finds_ingested_document_with_real_embedder():
    """Real model, real pipeline stages: ingest text, then retrieve it semantically."""
    from src.rag.services.chunking import ParentChildChunker
    from src.rag.services.embedding import EmbeddingService
    from src.rag.services.transformation import TransformationService

    embedder = EmbeddingService()
    s = QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name="real_search")
    s.init_collection()
    corpus = {
        "db-doc": "PostgreSQL replication lag spiked after the failover, and the database team is investigating.",
        "hr-doc": "The annual company picnic will be held in the park with games and catered lunch.",
    }
    for doc_id, text in corpus.items():
        meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id=doc_id)
        doc = TransformationService().normalize_document(doc_id=doc_id, raw_content=text, metadata=meta, source_ref=f"wiki:{doc_id}", title=doc_id)
        s.upsert_document_embeddings(doc_id, embedder.embed_children(ParentChildChunker().chunk_document(doc).children, meta))

    with patch("src.rag.services.retrieval.QdrantVectorStore", return_value=s), TestClient(app) as c:
        top = _search(c, query="why is the database replicating slowly").json()["results"][0]
    assert top["document_id"] == "db-doc"


def test_query_and_documents_are_embedded_with_the_configured_model(store):
    """Both sides of the cosine comparison must come from one model (BUG-008)."""
    import numpy as np

    from src.rag.models.documents import ChildChunk, ChunkRecord
    from src.rag.services.embedding import EmbeddingService

    meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="d-new")
    chunk = ChunkRecord(chunk_id="d-new_chunk_0", document_id="d-new", text="Deploy notes.", chunk_index=0, total_chunks=1,
                        char_offset=0, token_count=3)
    child = ChildChunk(chunk_id="d-new_chunk_0_c0", parent=chunk, text="Deploy notes.")
    with patch("src.rag.services.embedding.SentenceTransformer") as st:
        st.return_value.encode.return_value = np.array([_unit_vector(0.5)])
        record = EmbeddingService().embed_children([child], meta)[0]
        with patch("src.rag.services.retrieval.QdrantVectorStore", return_value=store), TestClient(app) as c:
            assert _search(c).status_code == 200

    # the app's warmup thread may add a third construction; every one must use the configured model
    assert len(st.call_args_list) >= 2
    assert {call.args[0] for call in st.call_args_list} == {settings.EMBEDDING_MODEL}
    assert record.embedding_model == settings.EMBEDDING_MODEL
