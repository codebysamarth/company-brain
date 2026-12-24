"""
Output endpoints for feeding simulated data into the real (or mock)
Data Ingestion & RAG pipeline. This is the module the user's "give output
endpoints for ingesting inputs into our pipeline" requirement maps to.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.bridge import get_pending_documents, run_export_batch
from app.database import get_db
from app.models import ExportLog
from app.schemas import ExportBatchRequest
from app.security import require_api_key

router = APIRouter(prefix="/bridge", tags=["bridge: pipeline output"], dependencies=[Depends(require_api_key)])


@router.get("/pending")
def pending(source_type: str | None = None, limit: int = 500, db: Session = Depends(get_db)):
    """PULL model: Team 1a's own scheduled job calls this (e.g. once every
    24h) and gets back ready-to-POST DocumentSubmissionRequest objects.
    Nothing is marked exported here — pulling is a read, not a commit; call
    /bridge/export-batch (or have the caller re-submit via the real
    ingestion endpoint) to advance the `exported` flag."""
    types = [source_type] if source_type else None
    return {"documents": get_pending_documents(db, types, limit)}


@router.post("/export-batch")
def export_batch(req: ExportBatchRequest, db: Session = Depends(get_db)):
    """PUSH model: actively POSTs every pending document to `target_url`
    (defaults to SIM_INGESTION_TARGET_URL, i.e. the built-in mock receiver)
    and marks each one exported on a 2xx response. This is the on-demand
    equivalent of the scheduler's daily auto-export job — use it to
    simulate 'the ingestion pipeline just ran its 24-hour batch' right now."""
    types = [t.value for t in req.source_types] if req.source_types else None
    return run_export_batch(db, req.target_url, types, req.limit, req.dry_run)


@router.get("/export-log")
def export_log(limit: int = 100, db: Session = Depends(get_db)):
    rows = db.query(ExportLog).order_by(ExportLog.attempted_at.desc()).limit(limit).all()
    return [
        {
            "source_type": r.source_type,
            "source_record_id": r.source_record_id,
            "target_url": r.target_url,
            "http_status": r.http_status,
            "success": r.success,
            "attempted_at": r.attempted_at.isoformat(),
            "response_snippet": r.response_snippet,
        }
        for r in rows
    ]
