"""Webhook engine: subscriber matching, HMAC signing, delivery attempts, retry exhaustion (Req 8, Properties 19-21)."""
import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.config.settings import settings
from src.rag.db.models import Base, WebhookDeliveryLog, WebhookSubscriberRecord
from src.rag.models.api import WebhookRegistrationRequest
from src.rag.models.schemas import TaskStage, WebhookEventType
from src.rag.services import webhook_service


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _subscriber(db, events, healthy=True, url="http://hooks.test/a"):
    sub = webhook_service.register(db, WebhookRegistrationRequest(url=url, event_types=events, secret="s3cret-key"))
    sub.is_healthy = healthy
    db.commit()
    return sub


def _response(code):
    return httpx.Response(code, request=httpx.Request("POST", "http://hooks.test/a"))


def test_signature_round_trips_with_subscriber_secret():
    body = b'{"event_type":"indexing.completed"}'
    sig = webhook_service.sign(body, "s3cret-key")
    assert sig == hmac.new(b"s3cret-key", body, hashlib.sha256).hexdigest()
    assert webhook_service.sign(body, "other") != sig


def test_emit_queues_only_healthy_subscribers_filtering_that_event(db):
    wanted = _subscriber(db, [WebhookEventType.INDEXING_COMPLETED])
    _subscriber(db, [WebhookEventType.INDEXING_FAILED])
    _subscriber(db, [WebhookEventType.INDEXING_COMPLETED], healthy=False)

    with patch("src.rag.services.webhook_service.celery_app.send_task") as send:
        queued = webhook_service.emit(db, WebhookEventType.INDEXING_COMPLETED, "doc-1", TaskStage.COMPLETED, task_id="t-1")

    assert queued == 1
    log = db.query(WebhookDeliveryLog).one()
    assert (log.subscriber_id, log.event_type, log.document_id, log.delivered, log.attempts) == (
        wanted.id, "indexing.completed", "doc-1", False, 0)
    kwargs = send.call_args.kwargs
    assert kwargs["queue"] == "low_priority"
    payload = json.loads(kwargs["kwargs"]["body"])
    # Property 19: required fields are present and non-null
    assert payload["event_type"] == "indexing.completed"
    assert payload["document_id"] == "doc-1"
    assert payload["processing_status"] == "completed"
    assert payload["timestamp"]
    assert payload["task_id"] == "t-1"


def test_emit_without_subscribers_dispatches_nothing(db):
    with patch("src.rag.services.webhook_service.celery_app.send_task") as send:
        assert webhook_service.emit(db, WebhookEventType.DOCUMENT_CREATED, "doc-1", TaskStage.QUEUED) == 0
    send.assert_not_called()


def _queued_delivery(db, events=(WebhookEventType.INDEXING_COMPLETED,)):
    sub = _subscriber(db, list(events))
    with patch("src.rag.services.webhook_service.celery_app.send_task") as send:
        webhook_service.emit(db, WebhookEventType.INDEXING_COMPLETED, "doc-1", TaskStage.COMPLETED)
    kwargs = send.call_args.kwargs["kwargs"]
    return sub, kwargs["delivery_id"], kwargs["body"]


def test_successful_attempt_posts_signed_body_and_records_delivery(db):
    sub, delivery_id, body = _queued_delivery(db)
    with patch("src.rag.services.webhook_service.httpx.post", return_value=_response(204)) as post:
        attempt = webhook_service.attempt_delivery(db, delivery_id, body)

    assert attempt.delivered and attempt.retry_in_seconds is None
    call = post.call_args
    assert call.args[0] == sub.url
    assert call.kwargs["content"] == body.encode()
    assert call.kwargs["timeout"] == settings.WEBHOOK_TIMEOUT_SECONDS
    headers = call.kwargs["headers"]
    assert headers["X-Webhook-Signature"] == webhook_service.sign(body.encode(), "s3cret-key")
    assert headers["X-Event-Type"] == "indexing.completed"
    log = db.get(WebhookDeliveryLog, delivery_id)
    assert (log.delivered, log.attempts, log.last_error) == (True, 1, None)


def test_retries_back_off_exponentially_then_mark_subscriber_unhealthy(db):
    """Property 21: 1 attempt + 5 retries (1, 2, 4, 8, 16 s), then unhealthy and logged."""
    sub, delivery_id, body = _queued_delivery(db)
    outcomes = [_response(500), httpx.TimeoutException("slow"), _response(404), httpx.ConnectError("down"),
                _response(503), _response(502)]
    delays = []
    with patch("src.rag.services.webhook_service.httpx.post", side_effect=outcomes):
        for _ in outcomes:
            attempt = webhook_service.attempt_delivery(db, delivery_id, body)
            assert not attempt.delivered
            delays.append(attempt.retry_in_seconds)

    assert delays == [1, 2, 4, 8, 16, None]
    log = db.get(WebhookDeliveryLog, delivery_id)
    assert (log.delivered, log.attempts) == (False, settings.WEBHOOK_MAX_RETRIES + 1)
    assert "502" in log.last_error
    db.refresh(sub)
    assert sub.is_healthy is False

    # ...and an unhealthy subscriber gets no further events
    with patch("src.rag.services.webhook_service.celery_app.send_task") as send:
        assert webhook_service.emit(db, WebhookEventType.INDEXING_COMPLETED, "doc-2", TaskStage.COMPLETED) == 0
    send.assert_not_called()


def test_attempt_for_removed_subscriber_is_dropped(db):
    sub, delivery_id, body = _queued_delivery(db)
    webhook_service.unregister(db, sub.id)
    with patch("src.rag.services.webhook_service.httpx.post") as post:
        attempt = webhook_service.attempt_delivery(db, delivery_id, body)
    post.assert_not_called()
    assert not attempt.delivered and attempt.retry_in_seconds is None


def test_celery_task_schedules_retry_with_the_attempt_delay(db):
    from src.rag.workers import tasks

    retry = MagicMock(side_effect=RuntimeError("retry raised"))
    with patch.object(tasks.deliver_webhook, "retry", retry), \
         patch("src.rag.workers.tasks.session_scope") as scope, \
         patch("src.rag.workers.tasks.webhook_service.attempt_delivery",
               return_value=webhook_service.WebhookAttempt(delivered=False, retry_in_seconds=4)):
        scope.return_value.__enter__.return_value = db
        with pytest.raises(RuntimeError, match="retry raised"):
            tasks.deliver_webhook(delivery_id="d-1", body="{}")
    assert retry.call_args.kwargs["countdown"] == 4


def test_secret_is_stored_for_signing_but_never_listed(db):
    sub = _subscriber(db, [WebhookEventType.DOCUMENT_DELETED])
    assert db.get(WebhookSubscriberRecord, sub.id).secret == "s3cret-key"
    assert "s3cret" not in webhook_service.to_response(sub).model_dump_json()


def test_emit_never_raises_when_the_queue_is_down(db):
    """Webhooks are best-effort: a broker outage must not turn a stored document or a delete into a 500."""
    from kombu.exceptions import OperationalError

    _subscriber(db, [WebhookEventType.DOCUMENT_CREATED])
    with patch("src.rag.services.webhook_service.celery_app.send_task", side_effect=OperationalError("refused")):
        queued = webhook_service.emit(db, WebhookEventType.DOCUMENT_CREATED, "doc-1", TaskStage.QUEUED)

    assert queued == 0
    log = db.query(WebhookDeliveryLog).one()
    assert not log.delivered and "queue unavailable" in log.last_error


def test_emit_never_waits_on_the_result_store(db):
    """send_task subscribes to the Redis result store unless told not to; with Redis down that alone retried ~60 s and
    raised RuntimeError (not OperationalError), turning a committed delete into a 500. Nothing reads webhook results."""
    _subscriber(db, [WebhookEventType.INDEXING_COMPLETED])
    with patch("src.rag.services.webhook_service.celery_app.send_task") as send:
        webhook_service.emit(db, WebhookEventType.INDEXING_COMPLETED, "doc-1", TaskStage.COMPLETED, task_id="t-1")
    assert send.call_args.kwargs["ignore_result"] is True
