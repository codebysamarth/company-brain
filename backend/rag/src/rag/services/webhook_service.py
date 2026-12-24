"""Webhook engine (Req 8): subscribers, event fan-out, HMAC-SHA256 signing, one delivery attempt at a time.

`emit` records a delivery row per matching healthy subscriber and queues `deliver_webhook` (low_priority queue).
Each run of that Celery task makes one `attempt_delivery`; retries are Celery countdowns (1, 2, 4, 8, 16 s), so a
dead endpoint never holds a worker slot that ingestion needs. After the last retry the subscriber is marked
unhealthy and receives nothing more until it is registered again.
"""
import hashlib
import hmac
import logging

import httpx
from kombu.exceptions import OperationalError
from sqlalchemy.orm import Session

from src.rag.config.settings import settings
from src.rag.db.models import WebhookDeliveryLog, WebhookSubscriberRecord, utc_now
from src.rag.models.api import WebhookPayload, WebhookRegistrationRequest, WebhookRegistrationResponse
from src.rag.models.documents import WebhookAttempt
from src.rag.models.schemas import TaskStage, WebhookEventType
from src.rag.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# Dispatched by name: workers.tasks imports the services, so importing the task here would be circular.
_DELIVER_TASK = "src.rag.workers.tasks.deliver_webhook"


def sign(body: bytes, secret: str) -> str:
    """X-Webhook-Signature: hex HMAC-SHA256 of the exact body bytes. Receivers recompute it with their secret."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def register(db: Session, request: WebhookRegistrationRequest) -> WebhookSubscriberRecord:
    sub = WebhookSubscriberRecord(url=request.url, secret=request.secret, event_types=[e.value for e in request.event_types])
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def list_subscribers(db: Session) -> list[WebhookSubscriberRecord]:
    return db.query(WebhookSubscriberRecord).order_by(WebhookSubscriberRecord.created_at).all()


def unregister(db: Session, subscriber_id: str) -> bool:
    """Remove a subscriber and its delivery log. False if it does not exist."""
    sub = db.get(WebhookSubscriberRecord, subscriber_id)
    if sub is None:
        return False
    db.delete(sub)
    db.commit()
    return True


def to_response(sub: WebhookSubscriberRecord) -> WebhookRegistrationResponse:
    return WebhookRegistrationResponse(
        subscriber_id=sub.id, url=sub.url, event_types=sub.event_types, is_healthy=sub.is_healthy, created_at=sub.created_at
    )


def emit(
    db: Session, event_type: WebhookEventType, document_id: str, status: TaskStage, task_id: str | None = None
) -> int:
    """Queue one signed delivery per healthy subscriber filtering on event_type. Returns how many were queued."""
    # ponytail: JSON-list membership filtered in Python; fine for a handful of subscribers.
    subscribers = [
        s for s in db.query(WebhookSubscriberRecord).filter(WebhookSubscriberRecord.is_healthy.is_(True)).all()
        if event_type.value in s.event_types
    ]
    if not subscribers:
        return 0
    body = WebhookPayload(
        event_type=event_type, document_id=document_id, timestamp=utc_now(), processing_status=status, task_id=task_id
    ).model_dump_json()
    deliveries = [
        WebhookDeliveryLog(subscriber_id=s.id, event_type=event_type.value, document_id=document_id, attempts=0)
        for s in subscribers
    ]
    db.add_all(deliveries)
    db.commit()
    queued = 0
    for delivery in deliveries:
        try:
            # ignore_result: otherwise send_task first waits on the Redis result store (a minute, then RuntimeError)
            celery_app.send_task(_DELIVER_TASK, kwargs={"delivery_id": delivery.id, "body": body}, queue="low_priority",
                                 ignore_result=True)
            queued += 1
        except OperationalError as exc:  # broker down: the event is dropped (row records why), the caller carries on
            delivery.last_error = f"queue unavailable: {exc}"
            logger.warning("Webhook %s for %s not queued: %s", event_type.value, document_id, exc)
    db.commit()
    return queued


def attempt_delivery(db: Session, delivery_id: str, body: str) -> WebhookAttempt:
    """POST the signed body once and record the outcome. Non-2xx, timeouts and connection errors are failures."""
    delivery = db.get(WebhookDeliveryLog, delivery_id)
    if delivery is None:  # subscriber unregistered since emit (its log rows cascade away)
        return WebhookAttempt(delivered=False)
    sub = delivery.subscriber
    raw = body.encode()
    headers = {"Content-Type": "application/json", "X-Webhook-Signature": sign(raw, sub.secret), "X-Event-Type": delivery.event_type}

    delivery.attempts += 1
    try:
        response = httpx.post(sub.url, content=raw, headers=headers, timeout=settings.WEBHOOK_TIMEOUT_SECONDS)
        error = None if response.is_success else f"HTTP {response.status_code}"
    except httpx.HTTPError as exc:
        error = f"{type(exc).__name__}: {exc}"

    delivery.delivered, delivery.last_error = error is None, error
    retries_used = delivery.attempts - 1
    retry_in = 2 ** retries_used if error and retries_used < settings.WEBHOOK_MAX_RETRIES else None
    if error and retry_in is None:
        sub.is_healthy = False
        logger.warning("Webhook %s unhealthy after %d attempts: %s", sub.url, delivery.attempts, error)
    db.commit()
    return WebhookAttempt(delivered=error is None, retry_in_seconds=retry_in)
