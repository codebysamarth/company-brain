"""
A stub of Team 1a's real Ingestion_Service, implementing just enough of
`POST /api/v1/documents` (Requirement 11 / the design doc's API spec) to
close the loop end-to-end without that service actually running: 202 +
task_id + status_url on success, 422 on a malformed payload, 401 on a bad
key. This is optional scaffolding — point /bridge/export-batch or your own
client at the real service instead once it exists, via `target_url` /
SIM_INGESTION_TARGET_URL.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MockIngestionReceipt
from app.schemas import DocumentSubmissionRequest

router = APIRouter(prefix="/mock-ingestion", tags=["mock ingestion pipeline (optional stub)"])


async def _verify_ingestion_key(x_api_key: str | None = Header(default=None)) -> str:
    from app.config import settings

    if not x_api_key or x_api_key != settings.ingestion_api_key:
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key")
    return x_api_key


@router.post("/api/v1/documents", status_code=202, dependencies=[Depends(_verify_ingestion_key)])
async def submit_document(payload: dict, db: Session = Depends(get_db)):
    try:
        doc = DocumentSubmissionRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors())

    task_id = str(uuid.uuid4())
    receipt = MockIngestionReceipt(
        task_id=task_id,
        source_type=doc.source_type.value,
        source_document_id=doc.source_document_id,
        title=doc.title,
        payload=doc.model_dump(mode="json"),
    )
    db.add(receipt)
    db.commit()

    return {"task_id": task_id, "status_url": f"/mock-ingestion/api/v1/tasks/{task_id}"}


@router.get("/api/v1/tasks/{task_id}", dependencies=[Depends(_verify_ingestion_key)])
def task_status(task_id: str, db: Session = Depends(get_db)):
    receipt = db.query(MockIngestionReceipt).filter(MockIngestionReceipt.task_id == task_id).first()
    if not receipt:
        raise HTTPException(status_code=404, detail="task not found")
    # The mock has no real pipeline behind it, so every accepted submission
    # is immediately "completed" — this endpoint exists for shape
    # compatibility, not to simulate processing latency.
    return {
        "task_id": task_id,
        "status": "completed",
        "stage": "completed",
        "document_id": receipt.source_document_id,
        "error_message": None,
        "created_at": receipt.received_at.isoformat(),
        "completed_at": receipt.received_at.isoformat(),
    }


@router.get("/inbox")
def inbox(limit: int = 50, db: Session = Depends(get_db)):
    """Not part of the real API contract — a convenience for the dashboard
    to show what the mock receiver has collected so far."""
    rows = (
        db.query(MockIngestionReceipt)
        .order_by(MockIngestionReceipt.received_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "task_id": r.task_id,
            "source_type": r.source_type,
            "source_document_id": r.source_document_id,
            "title": r.title,
            "received_at": r.received_at.isoformat(),
        }
        for r in rows
    ]
