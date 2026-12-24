"""Qdrant store for child-chunk points: a dense vector and a BM25 sparse vector each, searched as one hybrid.

The keyword side is Qdrant-native BM25: points carry term weights with BM25's length-normalised TF, and the
collection's IDF modifier supplies IDF at query time. Dense and keyword hits are fused by reciprocal rank (k=60),
exactly as experiment D measured (docs/EXPERIMENTS.md).
"""
import functools
import logging
import re
import time
import uuid
import zlib
from collections import Counter
from collections.abc import Iterator

from qdrant_client import QdrantClient
from qdrant_client.models import (
    DatetimeRange,
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    Modifier,
    PayloadSchemaType,
    PointStruct,
    Record,
    ScoredPoint,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)

from src.rag.config.settings import settings
from src.rag.models.api import SearchResultItem
from src.rag.models.documents import DocumentMetadata, EmbeddingRecord, RetrievalCandidate

logger = logging.getLogger(__name__)

_MAX_WRITE_RETRIES = 3
_UPSERT_BATCH = 256
# Source fields that are copies of the document (raw_html) or of its images (data: URIs, already their own chunks):
# kept out of point payloads, which every search result returns as source_metadata.
_PAYLOAD_EXCLUDED_EXTRA = {"raw_html", "images"}
_VECTOR_SIZE = 384
_DENSE, _KEYWORD = "dense", "bm25"  # named vectors on every point
_RRF_K = 60
_BM25_K1, _BM25_B = 1.2, 0.75
# ponytail: BM25's average document length is a constant, not tracked per collection: the mean terms per child
# (header included) measured on the experiment corpus (1148 children, 2026-10-22). Another corpus only shifts how
# hard length normalisation bites.
_BM25_AVG_TERMS = 65.0
_TERM = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)*")


def _terms(text: str) -> list[str]:
    """Lowercased words; identifiers like inc-9481, 7.14.2 or /v1/exports are kept whole and also split into parts."""
    whole = _TERM.findall(text.lower())
    return whole + [p for t in whole if re.search(r"[./-]", t) for p in re.split(r"[./-]", t) if p]


def _term_id(term: str) -> int:
    return zlib.crc32(term.encode())


def bm25_document_vector(text: str) -> SparseVector:
    """BM25 term-frequency weights for one child; Qdrant multiplies in IDF at query time."""
    tf = Counter(_terms(text))
    norm = _BM25_K1 * (1 - _BM25_B + _BM25_B * sum(tf.values()) / _BM25_AVG_TERMS)
    weights: Counter[int] = Counter()
    for term, n in tf.items():
        weights[_term_id(term)] += n * (_BM25_K1 + 1) / (n + norm)  # a crc32 collision merges two terms
    return SparseVector(indices=list(weights), values=list(weights.values()))


def bm25_query_vector(text: str) -> SparseVector:
    ids = sorted({_term_id(t) for t in _terms(text)})
    return SparseVector(indices=ids, values=[1.0] * len(ids))


def _by_document(document_ids: list[str]) -> Filter:
    return Filter(must=[FieldCondition(key="document_id", match=MatchAny(any=document_ids))])


@functools.cache
def _shared_client(host: str, port: int) -> QdrantClient:
    """One pooled client per endpoint; building a QdrantClient costs ~800ms (HTTP/SSL setup)."""
    return QdrantClient(host=host, port=port)


class QdrantVectorStore:
    """Manages Qdrant collection lifecycle, idempotent upserts, and vector search."""

    def __init__(
        self,
        host: str = settings.QDRANT_HOST,
        port: int = settings.QDRANT_PORT,
        collection_name: str = settings.QDRANT_COLLECTION_NAME,
        client: QdrantClient | None = None,
    ):
        self.collection_name = collection_name
        self.client = client or _shared_client(host, port)

    def init_collection(self) -> None:
        """Create collection and payload indices if they do not exist."""
        existing = {c.name for c in self.client.get_collections().collections}
        if self.collection_name not in existing:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={_DENSE: VectorParams(size=_VECTOR_SIZE, distance=Distance.COSINE)},
                sparse_vectors_config={_KEYWORD: SparseVectorParams(modifier=Modifier.IDF)},
            )

        index_fields = {
            "metadata.source_type": PayloadSchemaType.KEYWORD,
            "document_id": PayloadSchemaType.KEYWORD,
            "metadata.timestamp": PayloadSchemaType.DATETIME,
            "modality": PayloadSchemaType.KEYWORD,
        }
        for field_name, schema_type in index_fields.items():
            try:
                self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name=field_name,
                    field_schema=schema_type,
                )
            except Exception as exc:
                # ponytail: index may already exist on re-init; ignore duplicate errors
                logger.debug("Payload index for %s skipped: %s", field_name, exc)

    def upsert_document_embeddings(
        self, document_id: str, records: list[EmbeddingRecord]
    ) -> None:
        """Delete existing document vectors then upsert new points with retries."""
        points = [self._record_to_point(record) for record in records]
        last_error: Exception | None = None

        for attempt in range(_MAX_WRITE_RETRIES):
            try:
                self.delete_documents([document_id])
                # Qdrant refuses request bodies over 32 MB (~2.7k points); one upsert per batch keeps any size in.
                for start in range(0, len(points), _UPSERT_BATCH):
                    self.client.upsert(collection_name=self.collection_name, points=points[start : start + _UPSERT_BATCH])
                return
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Qdrant write attempt %s/%s failed: %s",
                    attempt + 1,
                    _MAX_WRITE_RETRIES,
                    exc,
                )
                if attempt + 1 < _MAX_WRITE_RETRIES:
                    time.sleep(0.1 * (attempt + 1))

        if last_error:
            raise last_error

    def delete_documents(self, document_ids: list[str]) -> None:
        """Delete every point whose payload document_id is in document_ids."""
        self.client.delete(collection_name=self.collection_name, points_selector=_by_document(document_ids))

    def count_document_points(self, document_id: str) -> int:
        return self.client.count(
            collection_name=self.collection_name, count_filter=_by_document([document_id]), exact=True
        ).count

    def rekey_document(self, old_id: str, new_id: str) -> None:
        """Point every vector stored under old_id at new_id (payload only, vectors untouched)."""
        self.client.set_payload(
            collection_name=self.collection_name, payload={"document_id": new_id}, points=_by_document([old_id])
        )

    def count_points(self) -> int:
        return self.client.count(collection_name=self.collection_name, exact=True).count

    def count_points_from_other_models(self, model: str) -> int:
        """Points not tagged with `model` (untagged legacy points included). Must be 0 for search to be meaningful."""
        return self.client.count(
            collection_name=self.collection_name,
            count_filter=Filter(must_not=[FieldCondition(key="embedding_model", match=MatchValue(value=model))]),
            exact=True,
        ).count

    def document_ids(self) -> set[str]:
        """Every distinct payload document_id in the collection."""
        # ponytail: full payload-only scroll, O(points). Fine for this corpus; upgrade path is client.facet("document_id").
        return {p.payload["document_id"] for p in self._scroll(with_payload=["document_id"], with_vectors=False)}

    def document_records(self, document_id: str) -> list[EmbeddingRecord]:
        """Every stored point of one document, vectors included, in chunk order."""
        points = self._scroll(scroll_filter=_by_document([document_id]), with_payload=True, with_vectors=True)
        return sorted((self._point_to_record(p) for p in points), key=lambda r: r.chunk_index)

    def _scroll(self, **kwargs) -> Iterator[Record]:
        offset = None
        while True:
            points, offset = self.client.scroll(collection_name=self.collection_name, limit=1000, offset=offset, **kwargs)
            yield from points
            if offset is None:
                return

    def search_hybrid(
        self, query_text: str, query_vector: list[float], limit: int, filters: dict | None = None
    ) -> list[RetrievalCandidate]:
        """Dense and BM25 child matches (limit each, same filters), fused by reciprocal rank, best first."""
        query_filter = self._build_filter(filters)
        searches = [(query_vector, _DENSE)]
        if (keyword := bm25_query_vector(query_text)).indices:
            searches.append((keyword, _KEYWORD))
        ranked_lists = [
            self.client.query_points(
                collection_name=self.collection_name, query=query, using=using, query_filter=query_filter,
                limit=limit, with_payload=True,
            ).points
            for query, using in searches
        ]
        return _fuse(ranked_lists)

    def _record_to_point(self, record: EmbeddingRecord) -> PointStruct:
        return PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_DNS, record.chunk_id)),
            vector={_DENSE: record.vector, _KEYWORD: bm25_document_vector(record.embedded_text)},
            payload={
                "chunk_text": record.chunk_text,
                "embedded_text": record.embedded_text,
                "document_id": record.document_id,
                "chunk_id": record.chunk_id,
                "chunk_index": record.chunk_index,
                "total_chunks": record.total_chunks,
                "modality": record.modality.value,
                "metadata": record.metadata.model_dump(mode="json", exclude={"extra": _PAYLOAD_EXCLUDED_EXTRA}),
                "embedding_model": record.embedding_model,
            },
        )

    @staticmethod
    def _point_to_record(point: Record) -> EmbeddingRecord:
        """Inverse of _record_to_point (the sparse vector is derived from embedded_text, so it is not read back)."""
        payload = point.payload
        return EmbeddingRecord(
            chunk_id=payload["chunk_id"],
            document_id=payload["document_id"],
            chunk_text=payload["chunk_text"],
            embedded_text=payload["embedded_text"],
            vector=point.vector[_DENSE],
            metadata=DocumentMetadata.model_validate(payload["metadata"]),
            modality=payload["modality"],
            chunk_index=payload["chunk_index"],
            total_chunks=payload["total_chunks"],
            embedding_model=payload["embedding_model"],
        )

    @staticmethod
    def _build_filter(filters: dict | None) -> Filter | None:
        if not filters:
            return None

        conditions = []
        if source_type := filters.get("source_type"):
            value = source_type.value if hasattr(source_type, "value") else source_type
            conditions.append(
                FieldCondition(
                    key="metadata.source_type",
                    match=MatchValue(value=value),
                )
            )
        if document_id := filters.get("document_id"):
            conditions.append(
                FieldCondition(key="document_id", match=MatchValue(value=document_id))
            )
        if modality := filters.get("modality"):
            value = modality.value if hasattr(modality, "value") else modality
            conditions.append(
                FieldCondition(key="modality", match=MatchValue(value=value))
            )

        date_from = filters.get("date_from")
        date_to = filters.get("date_to")
        if date_from or date_to:
            ts_range: dict = {}
            if date_from:
                ts_range["gte"] = date_from.isoformat()
            if date_to:
                ts_range["lte"] = date_to.isoformat()
            conditions.append(
                FieldCondition(
                    key="metadata.timestamp",
                    range=DatetimeRange(**ts_range),
                )
            )

        return Filter(must=conditions) if conditions else None


def _fuse(ranked_lists: list[list[ScoredPoint]]) -> list[RetrievalCandidate]:
    """Reciprocal rank fusion: each list adds 1 / (k + rank); the fused score is the candidate's relevance_score."""
    scores: dict[str, float] = {}
    points: dict[str, ScoredPoint] = {}
    for ranked in ranked_lists:
        for rank, point in enumerate(ranked, start=1):
            key = str(point.id)
            scores[key] = scores.get(key, 0.0) + 1 / (_RRF_K + rank)
            points.setdefault(key, point)
    return [_candidate(points[key], scores[key]) for key in sorted(scores, key=scores.get, reverse=True)]


def _candidate(point: ScoredPoint, score: float) -> RetrievalCandidate:
    payload = point.payload
    return RetrievalCandidate(
        embedded_text=payload["embedded_text"],
        parent_chunk_id=payload["chunk_id"].rsplit("_c", 1)[0],  # child ids are "<parent chunk_id>_c<n>"
        result=SearchResultItem(
            chunk_text=payload["chunk_text"],
            relevance_score=score,
            document_id=payload["document_id"],
            source_metadata=payload["metadata"],
            chunk_index=payload["chunk_index"],
            total_chunks=payload["total_chunks"],
            modality=payload["modality"],
        ),
    )
