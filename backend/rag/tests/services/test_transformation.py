"""Tests for TransformationService (Sprint 3: Checkpoint A)."""
import pytest
from datetime import datetime, timezone
from src.rag.models.schemas import SourceType
from src.rag.models.documents import DocumentMetadata, NormalizedDocument, ImageReference
from src.rag.services.transformation import TransformationService


@pytest.fixture
def service():
    return TransformationService()


def test_clean_html_strips_boilerplate(service):
    raw_html = """
    <html>
        <head>
            <style>body { color: red; }</style>
            <script>alert("malicious");</script>
        </head>
        <body>
            <nav><a href="/home">Nav Link</a></nav>
            <header>Header Banner</header>
            <main>
                <h1>Main Title</h1>
                <p>This is the first paragraph with <b>bold</b> and <i>italic</i> text.</p>
                <p>Second paragraph with <a href="https://example.com">a link</a>.</p>
            </main>
            <footer>Footer Copyright 2026</footer>
        </body>
    </html>
    """
    text, images = service.clean_html(raw_html)
    assert "alert" not in text
    assert "Nav Link" not in text
    assert "Header Banner" not in text
    assert "Footer Copyright" not in text
    assert "Main Title" in text
    assert "first paragraph with bold and italic text" in text
    assert "Second paragraph with a link" in text
    assert len(images) == 0


def test_clean_html_extracts_images(service):
    raw_html = """
    <div>
        <p>Before image paragraph context.</p>
        <figure>
            <img src="https://cdn.example.com/arch.png" alt="Architecture Diagram" title="System Architecture" />
            <figcaption>Figure 1: High Level Ingestion Architecture</figcaption>
        </figure>
        <p>After image paragraph context.</p>
    </div>
    """
    text, images = service.clean_html(raw_html)
    assert len(images) == 1
    img = images[0]
    assert img.url == "https://cdn.example.com/arch.png"
    assert img.alt_text == "Architecture Diagram"
    assert "Figure 1: High Level Ingestion Architecture" in img.caption
    assert img.surrounding_context is not None
    assert "image paragraph context" in img.surrounding_context


def test_clean_markdown(service):
    raw_md = """
    # Section Heading 1
    
    This is **bold** text and *italic* text with `inline_code`.
    
    Here is [FastAPI Documentation](https://fastapi.tiangolo.com/) for reference.
    
    ---
    
    ## Subheading 2
    
    * Bullet 1
    * Bullet 2
    
    ```python
    def foo():
        pass
    ```
    """
    cleaned = service.clean_markdown(raw_md)
    assert "Section Heading 1" in cleaned
    assert "bold text" in cleaned
    assert "italic text" in cleaned
    assert "inline_code" in cleaned
    assert "FastAPI Documentation" in cleaned
    assert "---" not in cleaned


def test_compute_content_hash(service):
    text = "Enterprise RAG Data Ingestion Pipeline"
    hash1 = service.compute_content_hash(text)
    hash2 = service.compute_content_hash(text)
    assert hash1 == hash2
    assert len(hash1) == 64  # SHA-256 hex string length
    
    diff_hash = service.compute_content_hash(text + " modified")
    assert hash1 != diff_hash


def test_normalize_document(service):
    metadata = DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-123",
        author="Alice",
        title="Knowledge Base Setup",
        timestamp=datetime.now(timezone.utc),
    )
    raw_content = """
    <html>
        <body>
            <h1>Knowledge Base Setup</h1>
            <p>Welcome to the corporate wiki. Here is an overview diagram:</p>
            <figure>
                <img src="/img/wiki_diag.png" alt="Wiki Diagram" />
                <figcaption>Overview Diagram</figcaption>
            </figure>
        </body>
    </html>
    """
    normalized = service.normalize_document(
        doc_id="doc-abc-123",
        raw_content=raw_content,
        metadata=metadata,
        source_ref="https://wiki.corp/page/123",
    )
    assert isinstance(normalized, NormalizedDocument)
    assert normalized.document_id == "doc-abc-123"
    assert normalized.title == "Knowledge Base Setup"
    assert "Welcome to the corporate wiki" in normalized.body_text
    assert normalized.raw_content_hash == service.compute_content_hash(normalized.body_text)
    assert len(normalized.image_references) == 1
    assert normalized.image_references[0].alt_text == "Wiki Diagram"
    assert normalized.source_reference == "https://wiki.corp/page/123"


def test_clean_markdown_strips_inline_html_and_wiki_images(service):
    raw_md = """
# AarambhSat – Attitude Direction and Control System
---
## Significance of ADCS 
• ADCS keeps the satellite <mark style="background: #BBFABBA6;">stable and correctly oriented </mark> 
• It helps point solar panels towards the Sun  
• It allows antennas to aim at Earth for communication  

---
## Project Photo
![[aarambhsat_cubesat.jpg]]
    """
    metadata = DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-sat",
        title="AarambhSat",
    )
    doc = service.normalize_document(
        doc_id="sat-001",
        raw_content=raw_md,
        metadata=metadata,
        source_ref="wiki://aarambhsat",
    )
    # Ensure inline HTML tags are stripped
    assert "<mark" not in doc.body_text
    assert "</mark>" not in doc.body_text
    assert "style=" not in doc.body_text
    assert "background:" not in doc.body_text
    # Ensure text inside mark tag is preserved
    assert "stable and correctly oriented" in doc.body_text
    # Ensure bullet symbols are cleaned
    assert "•" not in doc.body_text
    # Ensure wiki image tag is stripped from text and parsed into image_references
    assert "![[" not in doc.body_text
    assert len(doc.image_references) == 1
    assert "aarambhsat_cubesat.jpg" in (doc.image_references[0].url or "")



def test_markdown_image_title_is_not_part_of_the_url(service):
    """`![alt](url "title")`: the url ends at the space; alt is the bracket text, the title is the caption."""
    meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="w-1", title="T")
    doc = service.normalize_document("d-1", 'See chart.\n\n![p99 chart](http://h/media/a.png "Latency, last 7 days")', meta, "wiki:w-1")
    [ref] = doc.image_references
    assert (ref.url, ref.alt_text, ref.caption) == ("http://h/media/a.png", "p99 chart", "Latency, last 7 days")


def test_structured_metadata_images_complete_and_extend_body_images(service):
    """Req 10.1: sources also send `metadata.images` (alt, caption, surrounding context); merged by url."""
    url = "http://localhost:8001/media/abc"
    meta = DocumentMetadata(
        source_type=SourceType.EMAIL, source_document_id="e-1", title="T",
        extra={"images": [
            {"url": url, "alt_text": "Chart: p99 latency", "caption": "Latency chart", "surrounding_context": "Shared while discussing: latency."},
            {"url": "http://localhost:8001/media/only-meta", "alt_text": "Only in metadata"},
        ]},
    )
    raw = f'Dashboard is red.\n\n![Latency chart]({url} "Chart: p99 latency")\n\n![[diagram.png|Flow]]'
    doc = service.normalize_document("d-2", raw, meta, "email:e-1")
    refs = {r.url: r for r in doc.image_references}
    assert set(refs) == {url, "diagram.png", "http://localhost:8001/media/only-meta"}
    assert (refs[url].alt_text, refs[url].caption, refs[url].surrounding_context) == (
        "Chart: p99 latency", "Latency chart", "Shared while discussing: latency.")


def test_nul_bytes_are_removed_everywhere_postgres_stores_text(service):
    """Postgres text columns reject NUL, which failed the whole document at the chunk insert."""
    meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="w", title="Pay\x00roll")
    doc = service.normalize_document("d", "Payroll\x00 export.\n\nSecond\x00 part.", meta, "wiki:w")
    assert "\x00" not in doc.body_text + doc.title + "".join(s.text for s in doc.sections)
    assert service.content_hash("<p>a\x00b</p>") == service.content_hash("<p>ab</p>")
