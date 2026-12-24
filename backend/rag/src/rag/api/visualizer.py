"""Pipeline Visualisation endpoints for interactive multi-stage RAG inspection."""
import math
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from src.rag.models.documents import DocumentMetadata, IndexedDocument
from src.rag.models.schemas import SourceType
from src.rag.services.chunking import ParentChildChunker, TokenChunker
from src.rag.services import retrieval
from src.rag.services.document_service import register_document
from src.rag.services.indexing import index_document, preview_document
from src.rag.services.task_service import TaskService
from src.rag.services.transformation import TransformationService
from src.rag.services.vector_store import QdrantVectorStore

router = APIRouter(prefix="/api/v1/visualize", tags=["Pipeline Visualisation"])


class VisualizeProcessRequest(BaseModel):
    content: str
    source_type: SourceType = SourceType.WIKI
    source_document_id: str = "visual-demo-001"
    title: str = "Corporate Knowledge Document"
    author: str = "eng-team@company.internal"
    chunk_size: int = 512
    chunk_overlap: int = 0  # production parents have no overlap (experiment D)
    store_in_qdrant: bool = True


def cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """Compute cosine similarity between two unit-normalized or general vectors."""
    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = math.sqrt(sum(a * a for a in v1))
    norm2 = math.sqrt(sum(b * b for b in v2))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


@router.post("/process")
def process_pipeline_visualization(req: VisualizeProcessRequest) -> dict[str, Any]:
    """Run every indexing stage and return the intermediates; storing goes through the worker's path."""
    t0 = time.perf_counter()

    if not req.content or not req.content.strip():
        raise HTTPException(status_code=400, detail="Document content cannot be empty.")

    meta = DocumentMetadata(
        source_type=req.source_type,
        source_document_id=req.source_document_id,
        author=req.author,
        title=req.title,
    )
    # The dashboard's size/overlap tune the parent chunks; children stay at the production setting.
    chunker = ParentChildChunker(parent=TokenChunker(chunk_size=req.chunk_size, chunk_overlap=req.chunk_overlap))

    indexed: IndexedDocument | None = None
    qdrant_info: dict[str, Any] = {"stored": False, "status": "skipped"}
    if req.store_in_qdrant:
        try:
            indexed, qdrant_info = _store(req, meta, chunker)
        except Exception as exc:  # Postgres or Qdrant unreachable: still show the preview
            qdrant_info = {"stored": False, "error": str(exc)}
    # Duplicates, failed stores and preview-only runs key chunks by the source id; nothing is written for them.
    indexed = indexed or preview_document(req.source_document_id, req.content, meta, chunker)
    norm_doc, chunks, embedding_records = indexed.normalized, indexed.chunks, indexed.embeddings

    chunks_data = [
        {
            "chunk_id": c.chunk_id,
            "chunk_index": c.chunk_index,
            "total_chunks": c.total_chunks,
            "text": c.text,
            "token_count": c.token_count,
            "char_offset": c.char_offset,
            "modality": c.modality.value,
        }
        for c in chunks
    ]

    embeddings_preview = []
    vectors = [r.vector for r in embedding_records]

    for r in embedding_records:
        norm = math.sqrt(sum(x * x for x in r.vector))
        embeddings_preview.append({
            "chunk_id": r.chunk_id,
            "embedded_text": r.embedded_text,
            "chunk_index": r.chunk_index,
            "vector_dimension": len(r.vector),
            "l2_norm": round(norm, 5),
            "sample_values": [round(x, 4) for x in r.vector[:12]],
        })

    # Compute pairwise cosine similarity matrix
    similarity_matrix = []
    for i, v1 in enumerate(vectors):
        row = []
        for j, v2 in enumerate(vectors):
            sim = cosine_similarity(v1, v2)
            row.append(round(sim, 4))
        similarity_matrix.append(row)

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    return {
        "success": True,
        "duration_ms": duration_ms,
        "document": {
            "document_id": norm_doc.document_id,
            "title": norm_doc.title,
            "source_type": req.source_type.value,
            "content_hash": norm_doc.raw_content_hash,
            "image_count": len(norm_doc.image_references),
            "images": [i.model_dump(include={"url", "alt_text", "caption", "ocr_text"}) for i in norm_doc.image_references],
            "sections": [s.heading for s in norm_doc.sections],
            "char_count": len(norm_doc.body_text),
        },
        "chunks": chunks_data,
        "embeddings": embeddings_preview,
        "similarity_matrix": similarity_matrix,
        "qdrant": qdrant_info,
    }


def _store(
    req: VisualizeProcessRequest, meta: DocumentMetadata, chunker: ParentChildChunker
) -> tuple[IndexedDocument | None, dict[str, Any]]:
    """Register and index like the API + worker do. Returns no IndexedDocument when nothing was stored."""
    from src.rag.db.session import session_scope

    with session_scope() as db:
        doc, is_duplicate = register_document(
            db, req.source_type, req.source_document_id, req.title, TransformationService().content_hash(req.content)
        )
        if is_duplicate:
            return None, {"stored": False, "status": "duplicate", "duplicate_of": f"{doc.source_type}:{doc.source_document_id}"}

        task = TaskService.create_task(db, document_id=doc.id)
        store = QdrantVectorStore()
        try:
            indexed = index_document(db, store, task.id, req.content, meta, chunker=chunker)
        except Exception as exc:
            db.rollback()
            TaskService.mark_failed(db, task.id, str(exc))  # retryable, not stuck mid-pipeline
            return None, {"stored": False, "error": str(exc)}
        return indexed, {"stored": True, **_collection_stats(store), "points_upserted": len(indexed.embeddings)}


def _collection_stats(store: QdrantVectorStore) -> dict[str, Any]:
    coll = store.client.get_collection(store.collection_name)
    return {
        "collection_name": store.collection_name,
        "status": coll.status.value if hasattr(coll.status, "value") else str(coll.status),
        "total_collection_points": coll.points_count,
        "vector_dimension": coll.config.params.vectors["dense"].size,
        "distance_metric": coll.config.params.vectors["dense"].distance.value,
    }


class SearchQueryRequest(BaseModel):
    query: str
    top_k: int = 5


@router.post("/search")
def search_qdrant(req: SearchQueryRequest) -> dict[str, Any]:
    """Live search through the same retrieval module as POST /api/v1/search (dense candidates, then reranked)."""
    t0 = time.perf_counter()
    results = retrieval.search(req.query, top_k=req.top_k, filters={})
    duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    return {
        "query": req.query,
        "duration_ms": duration_ms,
        "total_results": len(results),
        "results": [
            {
                "chunk_text": r.chunk_text,
                "relevance_score": round(r.relevance_score, 4),
                "document_id": r.document_id,
                "chunk_index": r.chunk_index,
                "total_chunks": r.total_chunks,
                "modality": r.modality.value if hasattr(r.modality, "value") else str(r.modality),
            }
            for r in results
        ],
    }


@router.get("/qdrant-status")
def get_qdrant_status() -> dict[str, Any]:
    """Retrieve current Qdrant collection status."""
    try:
        stats = _collection_stats(QdrantVectorStore())
        return {"online": True, "points_count": stats.pop("total_collection_points"), **stats}
    except Exception as exc:
        return {"online": False, "error": str(exc)}


@router.get("/db-tables")
def get_postgres_tables() -> dict[str, Any]:
    """Retrieve live PostgreSQL records from documents, chunks, and tasks tables."""
    from src.rag.db.session import session_scope
    from src.rag.db.models import DocumentRecord, ChunkDBRecord, TaskRecord

    try:
        with session_scope() as db:
            docs = db.query(DocumentRecord).order_by(DocumentRecord.created_at.desc()).limit(50).all()
            chunks = db.query(ChunkDBRecord).order_by(ChunkDBRecord.document_id, ChunkDBRecord.chunk_index).limit(100).all()
            tasks = db.query(TaskRecord).order_by(TaskRecord.created_at.desc()).limit(50).all()

            return {
                "success": True,
                "counts": {
                    "documents": len(docs),
                    "chunks": len(chunks),
                    "tasks": len(tasks),
                },
                "documents": [
                    {
                        "id": d.id,
                        "source_type": d.source_type,
                        "source_document_id": d.source_document_id,
                        "title": d.title,
                        "status": d.status,
                        "chunk_count": d.chunk_count,
                        "raw_content_hash": d.raw_content_hash[:16] + "..." if d.raw_content_hash else "",
                        "created_at": d.created_at.isoformat() if d.created_at else None,
                    }
                    for d in docs
                ],
                "chunks": [
                    {
                        "id": c.id,
                        "document_id": c.document_id,
                        "chunk_index": c.chunk_index,
                        "total_chunks": c.total_chunks,
                        "token_count": c.token_count,
                        "char_offset": c.char_offset,
                        "modality": c.modality,
                        "text": c.text[:120] + "..." if len(c.text) > 120 else c.text,
                    }
                    for c in chunks
                ],
                "tasks": [
                    {
                        "id": t.id,
                        "document_id": t.document_id,
                        "stage": t.stage,
                        "error": t.error,
                        "history_count": len(t.status_history or []),
                        "created_at": t.created_at.isoformat() if t.created_at else None,
                        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
                    }
                    for t in tasks
                ],
            }
    except Exception as exc:
        return {"success": False, "error": str(exc), "documents": [], "chunks": [], "tasks": []}



class SinkDelivery(BaseModel):
    """One webhook as the demo receiver got it: the body is kept verbatim so the browser can check the HMAC."""
    received_at: datetime
    event_type: str | None
    signature: str | None
    body: str


# ponytail: in-memory, per API process, last 50 only. A demo receiver, not a subscriber store.
_sink: deque[SinkDelivery] = deque(maxlen=50)


@router.post("/webhook-sink")
async def webhook_sink_receive(request: Request) -> dict[str, str]:
    """Demo webhook subscriber: register its URL through /api/v1/webhooks to watch real deliveries arrive."""
    _sink.append(SinkDelivery(
        received_at=datetime.now(timezone.utc),
        event_type=request.headers.get("X-Event-Type"),
        signature=request.headers.get("X-Webhook-Signature"),
        body=(await request.body()).decode("utf8"),
    ))
    return {"status": "received"}


@router.get("/webhook-sink")
def webhook_sink_list() -> list[SinkDelivery]:
    return list(_sink)


@router.delete("/webhook-sink")
def webhook_sink_clear() -> dict[str, str]:
    _sink.clear()
    return {"status": "cleared"}
