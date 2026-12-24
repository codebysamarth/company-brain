"""Celery adapters: ingestion (extract, index, report stages, retry, emit indexing events), webhook delivery and the
scheduled source sync."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from celery.signals import worker_ready

from src.rag.config.settings import settings
from src.rag.connectors import sync as source_sync
from src.rag.db.session import session_scope
from sqlalchemy.orm import Session

from src.rag.models.schemas import TaskStage, WebhookEventType
from src.rag.services import document_service, webhook_service
from src.rag.services.extraction import SourceExtractor
from src.rag.services.indexing import index_document
from src.rag.services.task_service import TaskService
from src.rag.services.vector_store import QdrantVectorStore
from src.rag.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# Bad input (unknown source type, pydantic schema validation) fails identically on every attempt: reject it at once
# instead of retrying (Req 2.4). Everything else (Postgres, Qdrant, Redis, the model) is treated as transient.
_INVALID_INPUT = (ValueError,)


@worker_ready.connect
def sync_stores_on_start(**_: Any) -> None:
    """Bring Qdrant in line with Postgres after deletes that bypassed the API (psql, pgAdmin).

    The collection is created first: a new QDRANT_COLLECTION_NAME would otherwise 404 every delete until the first upsert.
    """
    try:
        store = QdrantVectorStore()
        store.init_collection()
        with session_scope() as db:
            report = document_service.sweep_orphans(db, store)
        logger.info("Startup Postgres->Qdrant sync: %s", report.model_dump())
    except Exception as exc:  # a store being down must not stop the worker from starting
        logger.warning("Startup Postgres->Qdrant sync skipped: %s", exc)


@worker_ready.connect
def start_restoring_orphaned_tasks(**_: Any) -> None:
    threading.Thread(target=_restore_orphaned_tasks, daemon=True, name="restore-unacked").start()


def _restore_orphaned_tasks() -> None:
    """Requeue tasks a killed worker still held (acks_late) once older than CELERY_VISIBILITY_TIMEOUT_SECONDS.

    Kombu does this only from the worker's async event loop, which the Windows solo worker never runs: a document
    whose worker was killed stayed mid-stage for good (chaos test). A Redis mutex inside kombu keeps workers from
    restoring the same message twice.
    """
    while True:
        try:
            with celery_app.connection_for_write() as conn:
                conn.default_channel.qos.restore_visible(num=100, interval=1)
        except Exception as exc:  # broker down: try again next round
            logger.warning("Restoring orphaned tasks skipped: %s", exc)
        time.sleep(30)


@celery_app.task(
    name="src.rag.workers.tasks.process_document_pipeline",
    bind=True,
    max_retries=3,
)
def process_document_pipeline(
    self,
    task_id: str,
    raw_payload: dict[str, Any],
) -> dict[str, Any]:
    """Extract, then `index_document` the task's document; every stage commits on the task so clients can poll it."""
    try:
        # One session for the run; every stage commits through TaskService, so progress stays visible.
        with session_scope() as db:
            if TaskService.get_task_status(db, task_id) is None:  # its document was deleted while the job waited
                logger.info("Task %s skipped: its document was deleted before indexing", task_id)
                return {"task_id": task_id, "status": "skipped"}
            TaskService.update_stage(db, task_id, TaskStage.EXTRACTING)
            text, metadata = SourceExtractor.extract(raw_payload.get("source_type"), raw_payload)
            indexed = index_document(db, QdrantVectorStore(), task_id, text, metadata)
            _notify(db, WebhookEventType.INDEXING_COMPLETED, indexed.normalized.document_id, TaskStage.COMPLETED, task_id)

        logger.info("Task %s completed successfully: %s chunks indexed", task_id, len(indexed.chunks))
        return {
            "task_id": task_id,
            "document_id": indexed.normalized.document_id,
            "status": TaskStage.COMPLETED.value,
            "total_chunks": len(indexed.chunks),
        }

    except Exception as exc:
        logger.exception("Pipeline failed for task %s: %s", task_id, exc)
        permanent = isinstance(exc, _INVALID_INPUT) or self.request.retries >= self.max_retries
        with session_scope() as db:
            if permanent:  # Req 3.4/3.5: FAILED (a re-submit retries it) and indexing.failed, only when nothing follows
                task = TaskService.mark_failed(db, task_id, str(exc))
                _notify(db, WebhookEventType.INDEXING_FAILED, task.document_id, TaskStage.FAILED, task_id)
            else:  # back in the queue: the reason is recorded, and the delete guard and dedup see a pending task
                TaskService.update_stage(db, task_id, TaskStage.QUEUED, error=str(exc))
        if permanent:
            raise exc
        raise self.retry(exc=exc, countdown=5 * (2 ** self.request.retries))


def _notify(db: Session, event: WebhookEventType, document_id: str, stage: TaskStage, task_id: str) -> None:
    """Webhooks are best-effort: a broker or subscriber problem must never fail or retry an ingestion."""
    try:
        webhook_service.emit(db, event, document_id, stage, task_id=task_id)
    except Exception as exc:
        db.rollback()
        logger.warning("Webhook emit %s for task %s skipped: %s", event.value, task_id, exc)


@celery_app.task(name="src.rag.workers.tasks.deliver_webhook", bind=True, max_retries=None)
def deliver_webhook(self, delivery_id: str, body: str) -> bool:
    """One signed POST. The delivery row counts attempts and decides retries (max_retries=None defers to it)."""
    with session_scope() as db:
        attempt = webhook_service.attempt_delivery(db, delivery_id, body)
    if attempt.retry_in_seconds is not None:
        raise self.retry(countdown=attempt.retry_in_seconds)
    return attempt.delivered


@celery_app.task(name="src.rag.workers.tasks.sync_sources")
def sync_sources(since_days: int | None = None, manager_id: str | None = None,
                 provider: str | None = None) -> dict[str, dict[str, int | str]]:
    """Pull of every manager's connected apps into the ingestion API (an API client, like the manual script). Beat runs
    it with the SOURCE_SYNC_SINCE_DAYS window; a manager connecting an app runs just that app with SOURCE_FIRST_SYNC_DAYS."""
    report = source_sync.sync(settings.SOURCE_SYNC_API_URL, settings.API_KEYS[0], since_days or settings.SOURCE_SYNC_SINCE_DAYS,
                              manager_id=manager_id, providers={provider} if provider else None)
    logger.info("Scheduled source sync: %s", report)
    return report
