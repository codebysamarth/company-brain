"""Tests for query-time retrieval: hybrid child candidates, cross-encoder rerank, one result per parent chunk."""
import math
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from qdrant_client import QdrantClient

from src.rag.config.settings import settings
from src.rag.models.api import SearchResultItem
from src.rag.models.documents import DocumentMetadata, EmbeddingRecord
from src.rag.models.schemas import SourceType
from src.rag.services.retrieval import Reranker, search
from src.rag.services.vector_store import QdrantVectorStore


def _item(doc_id: str, text: str) -> SearchResultItem:
    return SearchResultItem(chunk_text=text, relevance_score=0.7, document_id=doc_id, chunk_index=0, total_chunks=1)


def _mocked_reranker(scores: list[float]) -> Reranker:
    reranker = Reranker()
    reranker._model = MagicMock()
    reranker._model.predict.return_value = np.array(scores)
    return reranker


def test_rerank_orders_by_cross_encoder_score_and_keeps_top_k():
    reranker = _mocked_reranker([0.1, 0.9, 0.5])

    out = reranker.rerank("q", [_item("a", "A"), _item("b", "B"), _item("c", "C")], top_k=2)

    assert reranker._model.predict.call_args.args[0] == [("q", "A"), ("q", "B"), ("q", "C")]
    assert [r.document_id for r in out] == ["b", "c"]
    assert [r.relevance_score for r in out] == pytest.approx([0.9, 0.5])


def test_rerank_of_no_candidates_skips_the_model():
    reranker = _mocked_reranker([])

    assert reranker.rerank("q", [], top_k=5) == []
    reranker._model.predict.assert_not_called()


def _unit_vector(seed: float) -> list[float]:
    raw = [seed + i * 0.001 for i in range(384)]
    norm = math.sqrt(sum(v * v for v in raw))
    return [v / norm for v in raw]


def _child(doc_id: str, parent: int, child: int, seed: float) -> EmbeddingRecord:
    parent_id = f"{doc_id}_chunk_{parent}"
    return EmbeddingRecord(
        chunk_id=f"{parent_id}_c{child}", document_id=doc_id, vector=_unit_vector(seed), chunk_index=parent,
        total_chunks=2, chunk_text=f"parent {parent_id}", embedded_text=f"hdr\nchild {parent_id} {child}",
        metadata=DocumentMetadata(source_type=SourceType.WIKI, source_document_id=doc_id), embedding_model="test-model",
    )


def _search_over(records: list[EmbeddingRecord], reranker_scores, top_k: int):
    store = QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name="retrieval_test")
    store.init_collection()
    for doc_id in {r.document_id for r in records}:
        store.upsert_document_embeddings(doc_id, [r for r in records if r.document_id == doc_id])
    embedder = MagicMock()
    embedder.embed_query.return_value = _unit_vector(0.5)
    reranker = MagicMock()
    reranker.scores.side_effect = reranker_scores
    with patch("src.rag.services.retrieval.QdrantVectorStore", return_value=store), \
         patch("src.rag.services.retrieval.EmbeddingService", return_value=embedder), \
         patch("src.rag.services.retrieval.Reranker", return_value=reranker):
        results = search("which doc?", top_k=top_k, filters={})
    embedder.embed_query.assert_called_once_with("which doc?")
    return results, reranker


def test_search_reranks_only_the_head_of_the_fused_children_by_their_embedded_text():
    records = [_child(f"d{i}", 0, 0, i / 10) for i in range(settings.RERANK_CANDIDATES + 5)]
    results, reranker = _search_over(records, lambda q, texts: [0.5] * len(texts), top_k=settings.RERANK_CANDIDATES + 5)

    query, texts = reranker.scores.call_args.args
    assert query == "which doc?"
    assert len(texts) == settings.RERANK_CANDIDATES and all(t.startswith("hdr\nchild ") for t in texts)
    assert len(results) == settings.RERANK_CANDIDATES + 5
    # parents only reached below the reranked head keep fusion order with score 0.0
    assert [r.relevance_score for r in results[settings.RERANK_CANDIDATES:]] == [0.0] * 5


def test_search_returns_each_parent_once_at_its_best_child_rank_with_parent_text():
    records = [_child("a", 0, 0, 0.5), _child("a", 0, 1, 0.51), _child("a", 1, 0, 0.9), _child("b", 0, 0, 0.3)]
    best = {"hdr\nchild a_chunk_0 1": 0.95, "hdr\nchild b_chunk_0 0": 0.6}
    results, _ = _search_over(records, lambda q, texts: [best.get(t, 0.1) for t in texts], top_k=3)

    assert [r.chunk_text for r in results] == ["parent a_chunk_0", "parent b_chunk_0", "parent a_chunk_1"]
    assert [r.relevance_score for r in results] == pytest.approx([0.95, 0.6, 0.1])


def test_configured_reranker_ranks_the_answer_first_with_a_probability_score():
    """Real model: the score replaces cosine as relevance_score, so it must be a 0-1 probability, not a raw logit."""
    passages = [
        _item("deploy", "Deploys go out every Tuesday after the change advisory board approves them."),
        _item("status", "The Communications Lead posts an update on the public status page within 15 minutes."),
        _item("picnic", "The annual company picnic will be held in the park with games and catered lunch."),
    ]

    out = Reranker().rerank("how soon must customers be told about an outage?", passages, top_k=3)

    assert out[0].document_id == "status"
    assert all(0.0 <= r.relevance_score <= 1.0 for r in out)
    assert out[0].relevance_score > out[-1].relevance_score
