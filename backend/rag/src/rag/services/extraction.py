"""Source extraction engine for heterogeneous enterprise communication systems."""
from __future__ import annotations

import functools
import json
import logging
import time
from datetime import datetime
from typing import Any, Callable

from src.rag.models.documents import BatchCompletionEvent, BatchExtractionResult, DocumentMetadata
from src.rag.models.schemas import SourceType

logger = logging.getLogger(__name__)

def retry_with_backoff(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    backoff_factor: float = 2.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable:
    """Decorator for retrying transient I/O and extraction failures with exponential backoff."""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            delay = initial_delay
            last_err: Exception | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_err = e
                    if attempt == max_retries:
                        raise
                    time.sleep(delay)
                    delay *= backoff_factor
            if last_err:
                raise last_err
        return wrapper
    return decorator


def _parse_timestamp(ts: Any) -> datetime | None:
    if isinstance(ts, datetime):
        return ts
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    return None


def _field(payload: dict, name: str, *aliases: str) -> Any:
    """`name` from the request's top level (design-doc DocumentSubmissionRequest), else `name` or a source-specific
    alias in `metadata` (e.g. an email's `from`)."""
    metadata = payload.get("metadata") or {}
    for value in (payload.get(name), *(metadata.get(key) for key in (name, *aliases))):
        if value:
            return value
    return None


class SourceExtractor:
    """Extracts raw content and normalized metadata from heterogeneous sources."""

    @classmethod
    def _normalize_payload(cls, raw: dict | str) -> dict:
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {"content": raw, "metadata": {}, "source_document_id": "unknown"}
        return raw

    @classmethod
    def extract_email(cls, raw_payload: dict | str) -> tuple[str, DocumentMetadata]:
        payload = cls._normalize_payload(raw_payload)
        metadata_dict = payload.get("metadata", {})
        content = payload.get("content", "")
        
        doc_id = payload.get("source_document_id") or metadata_dict.get("source_document_id", "email-unspecified")
        title = _field(payload, "title", "subject")
        author = _field(payload, "author", "from")
        timestamp = _parse_timestamp(_field(payload, "timestamp", "sent_at"))

        extra = {
            "thread_id": metadata_dict.get("thread_id"),
            "to": metadata_dict.get("to", []),
            "cc": metadata_dict.get("cc", []),
            "raw_html": metadata_dict.get("raw_html"),
            "images": metadata_dict.get("images", []),
            "tags": metadata_dict.get("tags", []),
        }

        # ponytail: preserve full text representation for downstream tokenization
        text = f"{title}\n\n{content}" if title and title not in content else content
        meta = DocumentMetadata(
            source_type=SourceType.EMAIL,
            source_document_id=str(doc_id),
            author=author,
            timestamp=timestamp,
            title=title,
            extra=extra,
        )
        return text, meta

    @classmethod
    def extract_messaging(cls, raw_payload: dict | str) -> tuple[str, DocumentMetadata]:
        payload = cls._normalize_payload(raw_payload)
        metadata_dict = payload.get("metadata", {})
        content = payload.get("content", "")

        doc_id = payload.get("source_document_id") or metadata_dict.get("source_document_id", "msg-unspecified")
        author = _field(payload, "author")
        timestamp = _parse_timestamp(_field(payload, "timestamp", "posted_at"))

        extra = {
            "channel": metadata_dict.get("channel"),
            "thread_id": metadata_dict.get("thread_id") or metadata_dict.get("thread_ts"),
            "reactions": metadata_dict.get("reactions", {}),
            "images": metadata_dict.get("images", []),
        }

        meta = DocumentMetadata(
            source_type=SourceType.MESSAGING,
            source_document_id=str(doc_id),
            author=author,
            timestamp=timestamp,
            title=_field(payload, "title"),
            extra=extra,
        )
        return content, meta

    @classmethod
    def extract_ticketing(cls, raw_payload: dict | str) -> tuple[str, DocumentMetadata]:
        payload = cls._normalize_payload(raw_payload)
        metadata_dict = payload.get("metadata", {})
        content = payload.get("content", "")

        doc_id = payload.get("source_document_id") or metadata_dict.get("ticket_number") or "ticket-unspecified"
        title = _field(payload, "title", "subject")
        author = _field(payload, "author", "requester")
        timestamp = _parse_timestamp(_field(payload, "timestamp", "created_at"))

        extra = {
            "priority": metadata_dict.get("priority", "normal"),
            "status": metadata_dict.get("status", "open"),
            "tags": metadata_dict.get("tags", []),
            "images": metadata_dict.get("images", []),
            "comments_count": metadata_dict.get("comments_count", 0),
        }

        text = f"[{str(extra['priority'] or 'normal').upper()}] {title}\n\n{content}" if title and title not in content else content
        meta = DocumentMetadata(
            source_type=SourceType.TICKETING,
            source_document_id=str(doc_id),
            author=author,
            timestamp=timestamp,
            title=title,
            extra=extra,
        )
        return text, meta

    @classmethod
    def extract_wiki(cls, raw_payload: dict | str) -> tuple[str, DocumentMetadata]:
        payload = cls._normalize_payload(raw_payload)
        metadata_dict = payload.get("metadata", {})
        content = payload.get("content", "")

        doc_id = payload.get("source_document_id") or metadata_dict.get("source_document_id", "wiki-unspecified")
        title = _field(payload, "title") or "Untitled Document"
        author = _field(payload, "author")
        timestamp = _parse_timestamp(_field(payload, "timestamp", "updated_at"))

        extra = {
            "hierarchy": metadata_dict.get("hierarchy", []),
            "tags": metadata_dict.get("tags", []),
            "images": metadata_dict.get("images", []),
        }

        text = f"# {title}\n\n{content}" if title and title not in content else content
        meta = DocumentMetadata(
            source_type=SourceType.WIKI,
            source_document_id=str(doc_id),
            author=author,
            timestamp=timestamp,
            title=title,
            extra=extra,
        )
        return text, meta

    @classmethod
    def extract(
        cls,
        source_type: SourceType | str,
        raw_payload: dict | str,
    ) -> tuple[str, DocumentMetadata]:
        """Dispatch extraction based on source type."""
        st = source_type.value if isinstance(source_type, SourceType) else str(source_type)
        if st == SourceType.EMAIL.value:
            return cls.extract_email(raw_payload)
        elif st == SourceType.MESSAGING.value:
            return cls.extract_messaging(raw_payload)
        elif st == SourceType.TICKETING.value:
            return cls.extract_ticketing(raw_payload)
        elif st == SourceType.WIKI.value:
            return cls.extract_wiki(raw_payload)
        else:
            raise ValueError(f"Unsupported source type: {source_type}")

    @classmethod
    def extract_batch(cls, payloads: list[dict]) -> BatchExtractionResult:
        """Extract every payload; one failure never stops the batch. Logs the batch completion event (Req 1.5)."""
        extracted: list[tuple[str, DocumentMetadata]] = []
        failures: dict[str, str] = {}
        for payload in payloads:
            try:
                extracted.append(cls.extract(payload.get("source_type"), payload))
            except Exception as exc:
                failures[str(payload.get("source_document_id"))] = str(exc)
        event = BatchCompletionEvent(
            total=len(payloads), succeeded=len(extracted), failed=len(payloads) - len(extracted), failures=failures
        )
        logger.info("%s %s", event.event_type, event.model_dump_json(exclude={"event_type"}))
        return BatchExtractionResult(extracted=extracted, event=event)
