"""Query-time retrieval (experiment D): hybrid child matches, cross-encoder rerank, results grouped by parent chunk.

Both search endpoints (`api/search.py`, `api/visualizer.py`) call `search`, so ranking cannot drift between them.
"""
from typing import Any

import torch
from sentence_transformers import CrossEncoder

from src.rag.config.settings import settings
from src.rag.models.api import SearchResultItem
from src.rag.models.documents import RetrievalCandidate
from src.rag.services.embedding import EmbeddingService, load_model
from src.rag.services.vector_store import QdrantVectorStore


class Reranker:
    """Scores (query, chunk) pairs jointly, which settles the near-ties that separate bi-encoder vectors leave."""

    def __init__(self, model_name: str = settings.RERANKER_MODEL):
        self._model_name = model_name
        self._model: Any = None

    @property
    def model(self) -> Any:
        if self._model is None:
            self._model = load_model(CrossEncoder, self._model_name)
        return self._model

    def scores(self, query: str, texts: list[str]) -> list[float]:
        """0-1 relevance of each text to the query."""
        if not texts:
            return []
        # Explicit sigmoid: ms-marco models output raw logits, bge rerankers already a probability; same scale either way.
        return [float(s) for s in self.model.predict([(query, t) for t in texts], activation_fn=torch.nn.Sigmoid())]

    def rerank(self, query: str, results: list[SearchResultItem], top_k: int) -> list[SearchResultItem]:
        """Best top_k of results by cross-encoder score, which replaces relevance_score (a 0-1 probability)."""
        ranked = sorted(zip(self.scores(query, [r.chunk_text for r in results]), results), key=lambda p: p[0], reverse=True)
        return [r.model_copy(update={"relevance_score": score}) for score, r in ranked[:top_k]]


def search(query: str, top_k: int, filters: dict) -> list[SearchResultItem]:
    """Top_k parent chunks for query. Raises qdrant ApiException when Qdrant is unavailable.

    The best RERANK_CANDIDATES fused children are reranked; a parent takes its best child's place. Parents only
    reached through children below that head follow in fusion order with relevance_score 0.0 (not reranked).
    """
    vector = EmbeddingService().embed_query(query)
    fused = QdrantVectorStore().search_hybrid(query, vector, max(top_k, settings.HYBRID_CANDIDATES), filters)
    head, tail = fused[: settings.RERANK_CANDIDATES], fused[settings.RERANK_CANDIDATES :]
    scores = Reranker().scores(query, [c.embedded_text for c in head])
    scored = sorted(zip(scores, head), key=lambda p: p[0], reverse=True) + [(0.0, c) for c in tail]
    return _best_per_parent(scored, top_k)


def _best_per_parent(scored: list[tuple[float, RetrievalCandidate]], top_k: int) -> list[SearchResultItem]:
    """Each parent chunk once, at the rank of its best child."""
    seen: set[str] = set()
    results: list[SearchResultItem] = []
    for score, candidate in scored:
        if candidate.parent_chunk_id in seen:
            continue
        seen.add(candidate.parent_chunk_id)
        results.append(candidate.result.model_copy(update={"relevance_score": score}))
        if len(results) == top_k:
            break
    return results
