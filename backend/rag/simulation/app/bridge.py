"""
The bridge between this sandbox and a real (or mock) Ingestion_Service.

`get_pending_documents` implements the PULL integration style: Team 1a's
extraction stage (or a scheduled job on their side) calls
GET /bridge/pending itself, on whatever cadence it wants (e.g. every 24h),
and gets back ready-to-submit DocumentSubmissionRequest objects.

`run_export_batch` implements the PUSH integration style: this sandbox
actively POSTs each pending document to a configured ingestion endpoint —
this is the "the ingestion pipeline runs every 24 hours and drains
whatever's in the simulated store" behaviour the brief asked for, whether
triggered on demand (POST /bridge/export-batch) or by the scheduler's
daily auto-export job.

Both styles read from the same `exported` flag on each source table, so
they can't double-count each other.
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EmailMessage, ExportLog, SlackMessage, Ticket
from app.normalize import email_to_document, slack_to_document, ticket_to_document

_SOURCE_TABLES = {
    "email": (EmailMessage, email_to_document),
    "messaging": (SlackMessage, slack_to_document),
    "ticketing": (Ticket, ticket_to_document),
}


def get_pending_documents(db: Session, source_types: list[str] | None, limit: int) -> list[dict]:
    types = source_types or list(_SOURCE_TABLES.keys())
    # ponytail: ceiling division ensures rounding up so docs[:limit] returns exact requested limit
    per_source_limit = max(1, (limit + len(types) - 1) // max(1, len(types)))
    docs: list[dict] = []
    for st in types:
        model, to_doc = _SOURCE_TABLES[st]
        rows = db.query(model).filter(model.exported.is_(False)).limit(per_source_limit).all()
        for row in rows:
            docs.append(to_doc(row).model_dump(mode="json"))
    return docs[:limit]


def run_export_batch(
    db: Session,
    target_url: str | None,
    source_types: list[str] | None,
    limit: int,
    dry_run: bool,
) -> dict:
    target = target_url or settings.ingestion_target_url
    types = source_types or list(_SOURCE_TABLES.keys())

    attempted = 0
    succeeded = 0
    failed = 0
    per_source_limit = max(1, limit // max(1, len(types)))

    for st in types:
        model, to_doc = _SOURCE_TABLES[st]
        rows = db.query(model).filter(model.exported.is_(False)).limit(per_source_limit).all()

        for row in rows:
            doc = to_doc(row)
            payload = doc.model_dump(mode="json")
            attempted += 1

            if dry_run:
                succeeded += 1
                continue

            status_code = None
            success = False
            snippet = ""
            try:
                resp = httpx.post(
                    target,
                    json=payload,
                    headers={"X-API-Key": settings.ingestion_api_key, "Content-Type": "application/json"},
                    timeout=15.0,
                )
                status_code = resp.status_code
                success = 200 <= resp.status_code < 300
                snippet = resp.text[:500]
            except httpx.HTTPError as exc:
                snippet = str(exc)[:500]

            db.add(
                ExportLog(
                    source_type=st,
                    source_record_id=row.id if st != "ticketing" else row.ticket_number,
                    target_url=target,
                    http_status=status_code,
                    success=success,
                    response_snippet=snippet,
                )
            )

            if success:
                row.exported = True
                row.exported_at = datetime.now(timezone.utc)
                succeeded += 1
            else:
                failed += 1

    db.commit()
    return {
        "target_url": target,
        "attempted": attempted,
        "succeeded": succeeded,
        "failed": failed,
        "dry_run": dry_run,
    }
