"""Unit tests for SourceExtractor and retry backoff decorator."""
import pytest
from src.rag.models.schemas import SourceType
from src.rag.services.extraction import SourceExtractor, retry_with_backoff


def test_retry_with_backoff_success():
    attempts = 0

    @retry_with_backoff(max_retries=3, initial_delay=0.01, backoff_factor=1.5)
    def flaky_network_call():
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ConnectionError("Network blip")
        return "extracted_data"

    result = flaky_network_call()
    assert result == "extracted_data"
    assert attempts == 3


def test_retry_with_backoff_exhaustion():
    @retry_with_backoff(max_retries=2, initial_delay=0.01, backoff_factor=1.5)
    def failing_call():
        raise TimeoutError("Service unreachable")

    with pytest.raises(TimeoutError):
        failing_call()


def test_extract_email():
    payload = {
        "content": "Hi team,\n\nWe need to deploy the new ingress gateway.\n\nThanks,\nAlice",
        "source_type": "email",
        "source_document_id": "email-001",
        "metadata": {
            "title": "Ingress gateway update",
            "author": "alice@company.com",
            "timestamp": "2026-09-14T10:00:00Z",
            "thread_id": "thread-456",
            "to": ["bob@company.com"],
            "images": [
                {
                    "url": "http://assets/img1.png",
                    "alt_text": "Gateway architecture",
                    "caption": "Ingress Arch",
                    "surrounding_context": "diagram of gateway",
                }
            ]
        }
    }
    text, meta = SourceExtractor.extract(SourceType.EMAIL, payload)
    assert "Ingress gateway update" in text or "deploy the new ingress gateway" in text
    assert meta.source_type == SourceType.EMAIL
    assert meta.source_document_id == "email-001"
    assert meta.author == "alice@company.com"
    assert meta.title == "Ingress gateway update"
    assert len(meta.extra.get("images", [])) == 1


def test_extract_messaging():
    payload = {
        "content": "Server load is spiking on worker 3! Please check logs.",
        "source_type": "messaging",
        "source_document_id": "slack-msg-999",
        "metadata": {
            "author": "bob@company.com",
            "channel": "dev-ops-alerts",
            "thread_id": "1737400000.000100",
            "timestamp": "2026-09-14T11:30:00Z",
        }
    }
    text, meta = SourceExtractor.extract(SourceType.MESSAGING, payload)
    assert "Server load is spiking" in text
    assert meta.source_type == SourceType.MESSAGING
    assert meta.source_document_id == "slack-msg-999"
    assert meta.extra["channel"] == "dev-ops-alerts"


def test_extract_ticketing():
    payload = {
        "content": "Issue: Customer unable to reset MFA token.\nComment 1: Reset link sent.",
        "source_type": "ticketing",
        "source_document_id": "TCK-1002",
        "metadata": {
            "title": "MFA reset failure",
            "author": "support@company.com",
            "priority": "high",
            "tags": ["mfa", "auth"],
            "timestamp": "2026-09-14T12:00:00Z",
        }
    }
    text, meta = SourceExtractor.extract(SourceType.TICKETING, payload)
    assert "Customer unable to reset MFA" in text
    assert meta.source_type == SourceType.TICKETING
    assert meta.title == "MFA reset failure"
    assert meta.extra["priority"] == "high"


def test_extract_wiki():
    payload = {
        "content": "# Deployment Runbook\n\nRun `kubectl rollout restart deployment/app`.",
        "source_type": "wiki",
        "source_document_id": "wiki-deploy-01",
        "metadata": {
            "title": "Deployment Runbook",
            "author": "devops-lead@company.com",
            "tags": ["k8s", "runbook"],
        }
    }
    text, meta = SourceExtractor.extract(SourceType.WIKI, payload)
    assert "Deployment Runbook" in text
    assert meta.source_type == SourceType.WIKI
    assert meta.title == "Deployment Runbook"


def test_batch_extraction_emits_completion_event_with_counts(caplog):
    """Req 1.5 / Property 2: succeeded + failed == batch size, and the event is logged."""
    from src.rag.services.extraction import SourceExtractor

    payloads = [
        {"source_type": "email", "source_document_id": "e1", "content": "hi", "metadata": {}},
        {"source_type": "fax", "source_document_id": "f1", "content": "beep", "metadata": {}},
        {"source_type": "wiki", "source_document_id": "w1", "content": "page", "metadata": {"title": "W"}},
    ]
    with caplog.at_level("INFO"):
        batch = SourceExtractor.extract_batch(payloads)

    assert [m.source_document_id for _, m in batch.extracted] == ["e1", "w1"]
    event = batch.event
    assert (event.total, event.succeeded, event.failed) == (3, 2, 1)
    assert event.succeeded + event.failed == event.total
    assert event.failures == {"f1": "Unsupported source type: fax"}
    assert "batch.completed" in caplog.text


@pytest.mark.parametrize("source_type", list(SourceType))
def test_top_level_title_author_timestamp_are_preserved(source_type):
    """Property 1 / design DocumentSubmissionRequest: title, author and timestamp may come top-level, not in metadata."""
    payload = {
        "source_type": source_type.value, "source_document_id": "top-1", "content": "Body text.",
        "title": "Top title", "author": "top@corp.com", "timestamp": "2026-10-01T09:30:00+00:00", "metadata": {},
    }
    _, meta = SourceExtractor.extract(source_type, payload)
    assert (meta.source_type, meta.source_document_id, meta.title, meta.author, meta.timestamp.isoformat()) == (
        source_type, "top-1", "Top title", "top@corp.com", "2026-10-01T09:30:00+00:00")


@pytest.mark.parametrize("priority", [None, 2, "urgent"])
def test_ticket_priority_of_any_type_does_not_crash(priority):
    text, meta = SourceExtractor.extract(SourceType.TICKETING, {
        "source_document_id": "T-1", "content": "Paper stuck in tray 2", "metadata": {"priority": priority, "subject": "Printer"}})
    assert text.startswith(f"[{str(priority or 'normal').upper()}] Printer")
