"""Image analysis (Req 10.1): the text written on an image is read (OCR) and kept on its reference."""
import base64
import io
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw, ImageFont

from src.rag.config.settings import settings
from src.rag.models.documents import ImageReference
from src.rag.services import image_analysis


def _png(text: str) -> bytes:
    img = Image.new("RGB", (560, 120), "white")
    ImageDraw.Draw(img).text((20, 30), text, fill="black", font=ImageFont.load_default(size=48))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _data_uri(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode()


def _fake_engine(*lines: tuple[str, float]):
    seen: list[bytes] = []

    def engine(data: bytes):
        seen.append(data)
        return SimpleNamespace(txts=tuple(t for t, _ in lines), scores=tuple(s for _, s in lines))

    engine.seen = seen
    return engine


@pytest.fixture
def media_server():
    """A real HTTP server on 127.0.0.1 (an allowed host): path -> (status, content type, body)."""
    routes: dict[str, tuple[int, str, bytes]] = {}
    hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            status, ctype, body = routes.get(self.path, (404, "text/plain", b"missing"))
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", routes=routes, hits=hits)
    server.shutdown()


def test_text_drawn_on_an_inline_image_is_read():
    """Real RapidOCR on a generated PNG sent as a data URI."""
    [ref] = image_analysis.analyze([ImageReference(url=_data_uri(_png("ZEBRAFALCON 4471")), alt_text="diagram")])

    assert "ZEBRAFALCON" in ref.ocr_text and "4471" in ref.ocr_text
    assert ref.alt_text == "diagram"


def test_low_confidence_lines_are_dropped_and_the_rest_joined_in_order():
    engine = _fake_engine(("Q3 revenue", 0.98), ("#~%", 0.2), ("up 12%", 0.9))
    with patch.object(image_analysis, "_engine", return_value=engine):
        [ref] = image_analysis.analyze([ImageReference(url=_data_uri(b"png-bytes"))])

    assert ref.ocr_text == "Q3 revenue up 12%"


def test_image_without_readable_text_has_no_ocr_text():
    with patch.object(image_analysis, "_engine", return_value=_fake_engine()):
        [ref] = image_analysis.analyze([ImageReference(url=_data_uri(b"png-bytes"))])

    assert ref.ocr_text is None


def test_image_from_an_allowed_host_is_fetched_and_read(media_server):
    media_server.routes["/m/1"] = (200, "image/png", b"png-bytes")
    engine = _fake_engine(("Board deck", 0.99))
    with patch.object(image_analysis, "_engine", return_value=engine):
        [ref] = image_analysis.analyze([ImageReference(url=f"{media_server.url}/m/1")])

    assert ref.ocr_text == "Board deck" and engine.seen == [b"png-bytes"]


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data", "https://evil.test/a.png",
                                 "file:///etc/passwd", "images/local.png"])
def test_urls_outside_the_allowlist_are_never_fetched(url):
    """SSRF guard: image URLs come from the submitter, so only allowlisted hosts are fetched."""
    engine = _fake_engine(("x", 0.99))
    with patch.object(image_analysis, "_engine", return_value=engine), \
         patch.object(image_analysis.httpx, "Client") as client:
        [ref] = image_analysis.analyze([ImageReference(url=url, alt_text="kept")])

    client.assert_not_called()
    assert engine.seen == [] and ref.ocr_text is None and ref.alt_text == "kept"


def test_oversized_and_non_image_responses_are_skipped(media_server):
    media_server.routes["/big"] = (200, "image/png", b"x" * 2048)
    media_server.routes["/html"] = (200, "text/html", b"<html>login</html>")
    media_server.routes["/gone"] = (404, "image/png", b"")
    engine = _fake_engine(("x", 0.99))
    refs = [ImageReference(url=f"{media_server.url}/{p}") for p in ("big", "html", "gone")]
    with patch.object(image_analysis, "_engine", return_value=engine), \
         patch.object(settings, "IMAGE_MAX_BYTES", 1024):
        out = image_analysis.analyze(refs + [ImageReference(url=_data_uri(b"y" * 2048))])

    assert [r.ocr_text for r in out] == [None, None, None, None] and engine.seen == []


def test_unreachable_host_is_retried_three_times_then_skipped():
    """Req 1.4: an unreachable image source is retried with exponential backoff, then the image is skipped."""
    with patch.object(image_analysis, "_engine", return_value=_fake_engine(("x", 0.99))), \
         patch("src.rag.services.extraction.time.sleep") as sleep:
        [ref] = image_analysis.analyze([ImageReference(url="http://127.0.0.1:9/never.png")])

    assert ref.ocr_text is None
    assert [c.args[0] for c in sleep.call_args_list] == [1.0, 2.0]  # 3 attempts


def test_ocr_failure_skips_the_image_not_the_document():
    def broken(_):
        raise RuntimeError("cannot decode")

    refs = [ImageReference(url=_data_uri(b"bad")), ImageReference(url=None, caption="no url")]
    with patch.object(image_analysis, "_engine", return_value=broken):
        out = image_analysis.analyze(refs)

    assert [r.ocr_text for r in out] == [None, None] and out[1].caption == "no url"
