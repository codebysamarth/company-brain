"""Image analysis (Req 10.1): read the text written on a document's images (OCR), so it is chunked and searchable.

Image URLs come from whoever submits the document, so fetching is fenced: only `IMAGE_FETCH_ALLOWED_HOSTS`, no
redirects, an `image/*` content type and at most `IMAGE_MAX_BYTES`. An open fetch would let any API client make the
worker call internal services (SSRF). `data:` URIs are read inline.
"""
import base64
import functools
import logging
from typing import Any
from urllib.parse import urlparse

import httpx
from rapidocr import RapidOCR

from src.rag.config.settings import settings
from src.rag.models.documents import ImageReference
from src.rag.services.extraction import retry_with_backoff

logger = logging.getLogger(__name__)


def analyze(refs: list[ImageReference]) -> list[ImageReference]:
    """Copies of `refs` with `ocr_text` set to the text read from each image (None when there is none)."""
    return [ref.model_copy(update={"ocr_text": _ocr_text(ref.url)}) for ref in refs]


def _ocr_text(url: str | None) -> str | None:
    if not url:
        return None
    try:
        data = _image_bytes(url)
        if data is None:
            return None
        result = _engine()(data)
    except Exception as exc:
        # ponytail: an unreadable image is skipped (its alt/caption still make a chunk); the reason is only logged
        logger.warning("Image analysis skipped for %s: %s", url[:100], exc)
        return None
    lines = [t for t, s in zip(result.txts or (), result.scores or ()) if s >= settings.OCR_MIN_CONFIDENCE]
    return " ".join(lines) or None


def _image_bytes(url: str) -> bytes | None:
    """The image's bytes, or None when the URL is not one we may read (or is not an image within the size cap)."""
    if url.startswith("data:"):
        header, _, payload = url.partition(",")
        if not header.startswith("data:image/") or not header.endswith(";base64"):
            return None
        data = base64.b64decode(payload, validate=True)
        return data if len(data) <= settings.IMAGE_MAX_BYTES else None
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in settings.IMAGE_FETCH_ALLOWED_HOSTS:
        return None
    return _download(url)


@retry_with_backoff(max_retries=3, exceptions=(httpx.TransportError,))
def _download(url: str) -> bytes | None:
    """Unreachable hosts are retried (Req 1.4); an HTTP error, a non-image or an oversized body is not."""
    with httpx.Client(timeout=settings.IMAGE_FETCH_TIMEOUT_SECONDS, follow_redirects=False) as client:
        with client.stream("GET", url) as response:
            if response.status_code != 200 or not response.headers.get("content-type", "").startswith("image/"):
                return None
            data = bytearray()
            for part in response.iter_bytes():
                data += part
                if len(data) > settings.IMAGE_MAX_BYTES:
                    return None
            return bytes(data)


@functools.cache
def _engine() -> Any:
    """One RapidOCR (ONNX, CPU) per process: loading its models costs about a second."""
    engine = RapidOCR()
    logging.getLogger("RapidOCR").setLevel(logging.WARNING)  # it logs every model path at INFO
    return engine
