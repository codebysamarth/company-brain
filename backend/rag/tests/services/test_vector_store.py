"""Tests for QdrantVectorStore (Sprint 4)."""
import math
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from qdrant_client import QdrantClient
from qdrant_client.models import Distance

from src.rag.models.documents import DocumentMetadata, EmbeddingRecord
from src.rag.models.schemas import ContentModality, SourceType
from src.rag.services.vector_store import QdrantVectorStore


@pytest.fixture
def memory_client():
    return QdrantClient(location=":memory:")


@pytest.fixture
def vector_store(memory_client):
    store = QdrantVectorStore(client=memory_client, collection_name="test_knowledge")
    store.init_collection()
    return store


def _unit_vector(seed: float) -> list[float]:
    raw = [seed + i * 0.001 for i in range(384)]
    norm = math.sqrt(sum(v * v for v in raw))
    return [v / norm for v in raw]


def _make_record(
    chunk_id: str,
    document_id: str,
    vector: list[float],
    chunk_text: str,
    chunk_index: int = 0,
    total_chunks: int = 1,
    embedding_model: str = "test-model",
) -> EmbeddingRecord:
    metadata = DocumentMetadata(
        source_type=SourceType.EMAIL,
        source_document_id="email-001",
        timestamp=datetime(2026, 9, 28, tzinfo=timezone.utc),
    )
    return EmbeddingRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        chunk_text=chunk_text,
        embedded_text=chunk_text,
        vector=vector,
        metadata=metadata,
        modality=ContentModality.TEXT,
        chunk_index=chunk_index,
        total_chunks=total_chunks,
        embedding_model=embedding_model,
    )


def test_init_collection_creates_collection(memory_client):
    store = QdrantVectorStore(client=memory_client, collection_name="corp_test")
    store.init_collection()

    info = memory_client.get_collection("corp_test")
    assert info.config.params.vectors["dense"].size == 384
    assert info.config.params.vectors["dense"].distance == Distance.COSINE
    assert "bm25" in info.config.params.sparse_vectors


def test_init_collection_idempotent(vector_store, memory_client):
    vector_store.init_collection()
    info = memory_client.get_collection("test_knowledge")
    assert info is not None


def _hybrid(store, query_vector, text="", limit=10, filters=None):
    return store.search_hybrid(text, query_vector, limit, filters)


def test_upsert_and_dense_side_of_hybrid_search(vector_store):
    doc_id = "doc-search-1"
    query = _unit_vector(0.5)
    records = [
        _make_record("doc-search-1_chunk_0_c0", doc_id, query, "Exact match chunk text."),
        _make_record("doc-search-1_chunk_1_c0", doc_id, _unit_vector(0.1), "Less similar chunk text.", 1, 2),
    ]

    vector_store.upsert_document_embeddings(doc_id, records)
    results = _hybrid(vector_store, query, limit=2)

    assert len(results) == 2
    assert results[0].result.chunk_text == "Exact match chunk text."
    assert results[0].parent_chunk_id == "doc-search-1_chunk_0"
    assert results[0].result.document_id == doc_id
    assert results[0].result.relevance_score >= results[1].result.relevance_score


def test_keyword_side_finds_an_exact_identifier_the_dense_side_ranks_last(vector_store):
    query = _unit_vector(0.5)
    noise = [_make_record(f"n{i}_chunk_0_c0", f"n{i}", _unit_vector(0.5 + i / 1000), f"General note number {i}.")
             for i in range(5)]
    target = _make_record("t_chunk_0_c0", "t", _unit_vector(0.05), "Ticket INC-9481 tracks the export outage.")
    for r in noise + [target]:
        vector_store.upsert_document_embeddings(r.document_id, [r])

    dense_only = _hybrid(vector_store, query, limit=6)
    hybrid = _hybrid(vector_store, query, text="what is inc-9481 about?", limit=6)

    assert dense_only[-1].result.document_id == "t"
    assert hybrid[0].result.document_id == "t"


def test_upsert_replaces_existing_document_points(vector_store, memory_client):
    doc_id = "doc-replace-1"
    vector_store.upsert_document_embeddings(
        doc_id, [_make_record("doc-replace-1_chunk_0_c0", doc_id, _unit_vector(0.2), "Version one.")]
    )
    vector_store.upsert_document_embeddings(
        doc_id, [_make_record("doc-replace-1_chunk_v2_c0", doc_id, _unit_vector(0.3), "Version two.")]
    )

    results = _hybrid(vector_store, _unit_vector(0.3), text="version", filters={"document_id": doc_id})
    assert len(results) == 1
    assert results[0].result.chunk_text == "Version two."


def test_filters_apply_to_both_dense_and_keyword_sides(vector_store):
    vector = _unit_vector(0.7)
    vector_store.upsert_document_embeddings("doc-a", [_make_record("doc-a_chunk_0_c0", "doc-a", vector, "Wiki content.")])
    vector_store.upsert_document_embeddings("doc-b", [_make_record("doc-b_chunk_0_c0", "doc-b", vector, "Email content.")])

    results = _hybrid(vector_store, vector, text="email content", filters={"document_id": "doc-a"})
    assert [r.result.document_id for r in results] == ["doc-a"]


def test_upsert_retries_transient_errors():
    client = MagicMock()
    client.get_collections.return_value = MagicMock(collections=[])
    client.create_collection = MagicMock()

    store = QdrantVectorStore(client=client, collection_name="retry_test")
    store.init_collection()

    record = _make_record("retry_chunk_0", "doc-retry", _unit_vector(0.4), "Retry me.")
    client.delete.side_effect = [ConnectionError("transient"), None]
    client.upsert.side_effect = [None]

    store.upsert_document_embeddings("doc-retry", [record])

    assert client.delete.call_count == 2
    client.upsert.assert_called_once()


def test_upsert_raises_after_max_retries():
    client = MagicMock()
    client.get_collections.return_value = MagicMock(collections=[MagicMock(name="fail_test")])
    store = QdrantVectorStore(client=client, collection_name="fail_test")

    record = _make_record("fail_chunk_0", "doc-fail", _unit_vector(0.6), "Fail me.")
    client.delete.side_effect = ConnectionError("persistent")

    with pytest.raises(ConnectionError):
        store.upsert_document_embeddings("doc-fail", [record])

    assert client.delete.call_count == 3


def test_points_carry_their_embedding_model_and_384_dim_vectors(vector_store, memory_client):
    vector_store.upsert_document_embeddings("doc-1", [_make_record("doc-1_chunk_0", "doc-1", _unit_vector(0.2), "text", embedding_model="model-a")])

    point = memory_client.scroll("test_knowledge", with_payload=True, with_vectors=True)[0][0]
    assert point.payload["embedding_model"] == "model-a"
    assert len(point.vector["dense"]) == 384
    assert point.vector["bm25"].indices
    assert vector_store.count_points_from_other_models("model-a") == 0
    assert vector_store.count_points_from_other_models("model-b") == 1


def test_document_records_round_trip_in_chunk_order(vector_store):
    records = [_make_record(f"doc-1_chunk_{i}", "doc-1", _unit_vector(0.1 * (i + 1)), f"text {i}", i, 3) for i in range(3)]
    vector_store.upsert_document_embeddings("doc-1", list(reversed(records)))
    vector_store.upsert_document_embeddings("doc-2", [_make_record("doc-2_chunk_0", "doc-2", _unit_vector(0.9), "other")])

    stored = vector_store.document_records("doc-1")

    assert [r.model_dump(exclude={"vector"}) for r in stored] == [r.model_dump(exclude={"vector"}) for r in records]
    for got, want in zip(stored, records):
        assert got.vector == pytest.approx(want.vector, abs=1e-6)


def test_large_documents_are_upserted_in_batches():
    """Qdrant rejects request bodies over 32 MB; a ~1.5 MB document is ~40 MB of points, so one upsert never fits."""
    client = MagicMock()
    store = QdrantVectorStore(client=client, collection_name="batch_test")
    records = [_make_record(f"big_chunk_{i}", "big", _unit_vector(0.1), f"text {i}", i, 600) for i in range(600)]

    store.upsert_document_embeddings("big", records)

    sizes = [len(call.kwargs["points"]) for call in client.upsert.call_args_list]
    assert sum(sizes) == 600 and max(sizes) <= 256


def test_point_payload_drops_source_copies_search_would_return(vector_store, memory_client):
    """raw_html (a second copy of the content) and images (data: URIs) would ride along in every search result."""
    record = _make_record("doc-1_chunk_0", "doc-1", _unit_vector(0.2), "text")
    record.metadata.extra = {"raw_html": "<p>" + "x" * 20000 + "</p>", "images": [{"url": "data:image/png;base64,AAAA"}],
                             "thread_id": "t-1"}
    vector_store.upsert_document_embeddings("doc-1", [record])

    payload = memory_client.scroll("test_knowledge", with_payload=True)[0][0].payload
    assert payload["metadata"]["extra"] == {"thread_id": "t-1"}
