"""One experiment's own index: a Qdrant local-mode collection (dense) plus an in-process BM25 (keyword).

Every experiment gets a separate directory under experiments/_indexes, so chunkings and embedding models never mix.
Both retrievers apply the same access filter (metadata.acl must intersect the asking user's groups) and source filter.
"""
import math
import re
import shutil
from collections import Counter
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, FieldCondition, Filter, MatchAny, MatchValue, PointStruct, VectorParams

from experiments.harness.units import Unit

_COLLECTION = "experiment"
_TERM = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)*")


def _terms(text: str) -> list[str]:
    """Lowercased words; identifiers like inc-9481, 7.14.2 or /v1/exports are kept whole and also split into parts."""
    whole = _TERM.findall(text.lower())
    return whole + [p for t in whole if re.search(r"[./-]", t) for p in re.split(r"[./-]", t) if p]


class _BM25:
    """Okapi BM25 (k1=1.2, b=0.75). ponytail: in-process over a small corpus; a deployment would use Qdrant sparse vectors."""

    def __init__(self, texts: list[str], k1: float = 1.2, b: float = 0.75):
        self._tf = [Counter(_terms(t)) for t in texts]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = sum(self._len) / len(self._len)
        df = Counter(term for tf in self._tf for term in tf)
        n = len(texts)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self._k1, self._b = k1, b

    def scores(self, query: str, allowed: list[int]) -> list[tuple[int, float]]:
        q = set(_terms(query))
        out = []
        for i in allowed:
            tf, norm = self._tf[i], self._k1 * (1 - self._b + self._b * self._len[i] / self._avg)
            s = sum(self._idf[t] * tf[t] * (self._k1 + 1) / (tf[t] + norm) for t in q if t in tf)
            if s > 0:
                out.append((i, s))
        return sorted(out, key=lambda p: p[1], reverse=True)


def _visible(u: Unit, groups: tuple[str, ...], filters: dict) -> bool:
    return bool(set(u.doc.acl) & set(groups)) and filters.get("source_type", u.doc.source_type) == u.doc.source_type


class Index:
    def __init__(self, path: Path, units: list[Unit], vectors: list[list[float]]):
        assert len(units) == len(vectors), "an embedding was skipped"
        shutil.rmtree(path, ignore_errors=True)
        self.path, self.units = path, units
        self._client = QdrantClient(path=str(path))
        self._client.create_collection(_COLLECTION, vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE))
        for start in range(0, len(units), 256):
            self._client.upsert(_COLLECTION, [
                PointStruct(id=i, vector=v, payload={"uid": u.uid, "doc_id": u.doc.doc_id, "source_type": u.doc.source_type,
                                                     "acl": list(u.doc.acl)})
                for i, (u, v) in enumerate(zip(units, vectors)) if start <= i < start + 256])
        self._bm25 = _BM25([u.text for u in units])

    def dense(self, vector: list[float], k: int, groups: tuple[str, ...], filters: dict) -> list[tuple[Unit, float]]:
        conditions = [FieldCondition(key="acl", match=MatchAny(any=list(groups)))]
        if "source_type" in filters:
            conditions.append(FieldCondition(key="source_type", match=MatchValue(value=filters["source_type"])))
        assert set(filters) <= {"source_type"}, f"unsupported filter {filters}"
        hits = self._client.query_points(_COLLECTION, query=vector, query_filter=Filter(must=conditions), limit=k).points
        return [(self.units[h.id], h.score) for h in hits]

    def keyword(self, query: str, k: int, groups: tuple[str, ...], filters: dict) -> list[tuple[Unit, float]]:
        allowed = [i for i, u in enumerate(self.units) if _visible(u, groups, filters)]
        return [(self.units[i], s) for i, s in self._bm25.scores(query, allowed)[:k]]

    def disk_bytes(self) -> int:
        return sum(f.stat().st_size for f in self.path.rglob("*") if f.is_file())

    def close(self) -> None:
        self._client.close()
