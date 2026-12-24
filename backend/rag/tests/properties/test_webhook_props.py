"""Properties 19-21: webhooks (payload, HMAC signature, retry exhaustion)."""
import hashlib
import hmac
import json
from unittest.mock import patch

import httpx
from hypothesis import given
from hypothesis import strategies as st

from src.rag.config.settings import settings
from src.rag.models.api import WebhookRegistrationRequest
from src.rag.models.schemas import TaskStage, WebhookEventType
from src.rag.services import webhook_service
from tests.properties._support import fresh_db, ids

secrets = st.text(min_size=1, max_size=64)
_SEND = "src.rag.services.webhook_service.celery_app.send_task"


def _subscribe(db, secret: str):
    request = WebhookRegistrationRequest(url="https://hooks.test/in", event_types=list(WebhookEventType), secret=secret)
    return webhook_service.register(db, request)


@given(event=st.sampled_from(WebhookEventType), document_id=ids, status=st.sampled_from(TaskStage),
       task_id=st.one_of(st.none(), ids), secret=secrets)
def test_p19_p20_payload_fields_and_signature_round_trip(event, document_id, status, task_id, secret):
    """Property 19: the delivered payload has non-null event_type, document_id, timestamp and processing_status.
    Property 20: X-Webhook-Signature is the HMAC-SHA256 hex of the exact body bytes under the subscriber's secret,
    and a receiver recomputing it gets the same value."""
    with fresh_db() as db, patch(_SEND) as send, \
         patch.object(webhook_service.httpx, "post", return_value=httpx.Response(200)) as post:
        _subscribe(db, secret)
        assert webhook_service.emit(db, event, document_id, status, task_id=task_id) == 1
        queued = send.call_args.kwargs["kwargs"]
        webhook_service.attempt_delivery(db, queued["delivery_id"], queued["body"])

    sent = post.call_args.kwargs
    payload = json.loads(sent["content"])
    assert all(payload[f] is not None for f in ("event_type", "document_id", "timestamp", "processing_status"))
    assert (payload["event_type"], payload["document_id"], payload["processing_status"]) == (
        event.value, document_id, status.value)
    received = hmac.new(secret.encode(), sent["content"], hashlib.sha256).hexdigest()
    assert sent["headers"]["X-Webhook-Signature"] == received == webhook_service.sign(sent["content"], secret)


@given(st.binary(max_size=2048), secrets)
def test_p20_signature_matches_an_independent_hmac_for_any_bytes(body, secret):
    """Property 20 over arbitrary bodies and secrets."""
    assert webhook_service.sign(body, secret) == hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


failures = st.sampled_from([httpx.Response(500), httpx.Response(404), httpx.ConnectError("refused"),
                            httpx.ReadTimeout("slow")])


@given(st.lists(failures, min_size=settings.WEBHOOK_MAX_RETRIES + 1, max_size=settings.WEBHOOK_MAX_RETRIES + 1))
def test_p21_exhausted_retries_mark_unhealthy_and_stop_dispatch(outcomes):
    """Property 21: a subscriber failing the first attempt and all 5 retries (any mix of HTTP errors, timeouts,
    refused connections) is unhealthy, the retries back off 1, 2, 4, 8, 16 s, and later events skip it."""
    with fresh_db() as db, patch(_SEND) as send, \
         patch.object(webhook_service.httpx, "post", side_effect=outcomes):
        sub = _subscribe(db, "s3cret")
        webhook_service.emit(db, WebhookEventType.INDEXING_COMPLETED, "doc-1", TaskStage.COMPLETED)
        queued = send.call_args.kwargs["kwargs"]
        waits = [webhook_service.attempt_delivery(db, queued["delivery_id"], queued["body"]).retry_in_seconds
                 for _ in outcomes]

        db.refresh(sub)
        assert waits == [1, 2, 4, 8, 16, None] and sub.is_healthy is False
        send.reset_mock()
        assert webhook_service.emit(db, WebhookEventType.INDEXING_FAILED, "doc-2", TaskStage.FAILED) == 0
        send.assert_not_called()
