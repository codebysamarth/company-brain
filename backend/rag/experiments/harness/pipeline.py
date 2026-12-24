"""Experiment configuration and the query path: candidates -> optional hybrid fusion -> optional rerank -> parents -> context.

Dense search embeds the query through the production `EmbeddingService.embed_query` (bge query instruction; none for
models without one) and reranking is the production `Reranker`, so the baseline here is the deployed search path.
"""
import time
from dataclasses import dataclass

import tiktoken

from experiments.harness.index import Index
from experiments.harness.units import Unit
from src.rag.config.settings import settings
from src.rag.models.api import SearchResultItem
from src.rag.services.embedding import EmbeddingService
from src.rag.services.retrieval import Reranker

DEPTH = 20  # ranked list length every metric is computed on (Recall@20)
HYBRID_CANDIDATES = 30  # per retriever, before reciprocal rank fusion
RRF_K = 60
BUDGETS = (2000, 1000)  # answering-LLM context budgets in cl100k tokens; the first is primary
_CL100K = tiktoken.get_encoding("cl100k_base")


@dataclass(frozen=True)
class Config:
    name: str
    chunking: str = "flat"  # "prod" (worker as deployed) | "flat" (model tokenizer) | "parent_child"
    chunk_size: int = 510  # model tokens; child size for parent_child
    chunk_overlap: int = 50
    parent_size: int = 512  # cl100k tokens per parent window (sections longer than this are split)
    embed_model: str = settings.EMBEDDING_MODEL
    header: bool = False  # contextual metadata prefixed to each child before embedding / BM25 / rerank
    hybrid: bool = False  # dense + BM25 with reciprocal rank fusion
    rerank: bool = True
    rerank_candidates: int = settings.RERANK_CANDIDATES


@dataclass(frozen=True)
class Retrieval:
    ranked: list[Unit]  # what the context is built from: chunks, or deduplicated parents
    top_score: float  # reranker probability, else dense cosine / RRF score; drives abstention
    seconds: float
    cpu_seconds: float


def tokens(text: str) -> int:
    return len(_CL100K.encode(text))


def context_block(n: int, u: Unit) -> str:
    """Same layout for every experiment: citation number, title, source and date (the date settles stale versions)."""
    return f"[{n}] {u.doc.title} ({u.doc.source_type}, {u.doc.date})\n{u.body}\n"


def build_context(ranked: list[Unit], budget: int) -> tuple[list[Unit], int]:
    """Greedy in rank order; a unit that does not fit is skipped, never cut."""
    chosen, used = [], 0
    for u in ranked:
        cost = tokens(context_block(len(chosen) + 1, u))
        if used + cost <= budget:
            chosen.append(u)
            used += cost
    return chosen, used


class Pipeline:
    def __init__(self, config: Config, index: Index, embedder: EmbeddingService, reranker: Reranker):
        self.config, self.index, self.embedder, self.reranker = config, index, embedder, reranker

    def retrieve(self, query: str, groups: tuple[str, ...], filters: dict) -> Retrieval:
        wall, cpu = time.perf_counter(), time.process_time()
        c = self.config
        dense = self.index.dense(self.embedder.embed_query(query), max(DEPTH, HYBRID_CANDIDATES if c.hybrid else 0, c.rerank_candidates), groups, filters)
        if c.hybrid:
            ranked = _rrf([dense, self.index.keyword(query, HYBRID_CANDIDATES, groups, filters)])
        else:
            ranked = dense
        if c.rerank and ranked:
            head = self._rerank(query, [u for u, _ in ranked[:c.rerank_candidates]])
            ranked = head + ranked[c.rerank_candidates:]
        top_score = ranked[0][1] if ranked else 0.0
        units = [u for u, _ in ranked[:DEPTH]]
        if c.chunking == "parent_child":
            units = list({u.parent.uid: u.parent for u in units}.values())  # dict keeps first-seen (rank) order
        return Retrieval(units, top_score, time.perf_counter() - wall, time.process_time() - cpu)

    def _rerank(self, query: str, units: list[Unit]) -> list[tuple[Unit, float]]:
        by_uid = {u.uid: u for u in units}
        items = [SearchResultItem(chunk_text=u.text, relevance_score=0.0, document_id=u.uid, chunk_index=0, total_chunks=1) for u in units]
        return [(by_uid[r.document_id], r.relevance_score) for r in self.reranker.rerank(query, items, len(items))]


def _rrf(lists: list[list[tuple[Unit, float]]]) -> list[tuple[Unit, float]]:
    scores: dict[str, float] = {}
    units: dict[str, Unit] = {}
    for ranked in lists:
        for rank, (u, _) in enumerate(ranked, start=1):
            scores[u.uid] = scores.get(u.uid, 0.0) + 1 / (RRF_K + rank)
            units[u.uid] = u
    return sorted(((units[uid], s) for uid, s in scores.items()), key=lambda p: p[1], reverse=True)
