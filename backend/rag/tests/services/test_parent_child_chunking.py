"""Production chunking: structure sections -> parent windows -> header-prefixed child windows (experiment D)."""
from datetime import datetime, timezone

from src.rag.models.documents import DocumentMetadata
from src.rag.models.schemas import ContentModality, SourceType
from src.rag.services.chunking import ParentChildChunker, TokenChunker, model_token_chunker
from src.rag.services.transformation import TransformationService

RAW = """# Travel Policy

Intro paragraph about travel for all staff.

Hotel caps

The nightly hotel cap is 180 USD in tier-one cities. Book through the portal.

Meals

Meals are reimbursed up to 60 USD per day. Alcohol is never reimbursed.

![Expense form screenshot](https://img.test/form.png)
"""


def _doc(raw=RAW, ts=datetime(2026, 3, 1, tzinfo=timezone.utc)):
    meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="w-1", title="Travel Policy", timestamp=ts)
    return TransformationService().normalize_document("doc-uuid", raw, meta, "wiki:w-1")


def test_sections_split_at_headings_and_keep_the_heading_text():
    sections = _doc().sections
    assert [s.heading for s in sections] == ["Travel Policy", "Hotel caps", "Meals"]
    assert sections[1].text.startswith("Hotel caps\nThe nightly hotel cap is 180 USD")
    assert all(s.text in _doc().body_text for s in sections)


def test_html_is_one_section():
    doc = _doc(raw="<html><body><p>Hello team.</p><p>The outage is fixed.</p></body></html>")
    assert [s.text for s in doc.sections] == [doc.body_text]


def test_parents_never_cross_sections_and_children_carry_a_contextual_header():
    chunked = ParentChildChunker().chunk_document(_doc())
    text_parents = [p for p in chunked.parents if p.modality == ContentModality.TEXT]

    assert [p.text.split("\n")[0] for p in text_parents] == ["Travel Policy", "Hotel caps", "Meals"]
    assert [p.chunk_index for p in chunked.parents] == list(range(len(chunked.parents)))
    assert {p.total_chunks for p in chunked.parents} == {len(chunked.parents)}
    assert len({c.chunk_id for c in chunked.children}) == len(chunked.children)

    hotel = next(c for c in chunked.children if "hotel cap" in c.text)
    assert hotel.text.startswith("Travel Policy > Hotel caps | wiki | 2026-03-01\n")
    assert hotel.parent.text == text_parents[1].text
    assert hotel.chunk_id.startswith(f"{hotel.parent.chunk_id}_c")
    # the parent's offset points at its text in the body
    body = _doc().body_text
    assert body[hotel.parent.char_offset:].startswith(hotel.parent.text[:20])


def test_image_reference_is_an_image_derived_parent_with_one_child():
    chunked = ParentChildChunker().chunk_document(_doc())
    image = [p for p in chunked.parents if p.modality == ContentModality.IMAGE_DERIVED]
    assert len(image) == 1 and "Expense form screenshot" in image[0].text
    kids = [c for c in chunked.children if c.parent.chunk_id == image[0].chunk_id]
    assert len(kids) == 1 and kids[0].text.startswith("Travel Policy | wiki | 2026-03-01\n")


def test_children_are_sized_in_embedding_model_tokens_with_overlap():
    sentence = "The incident commander pages the database on-call engineer within five minutes of an alert. "
    doc = _doc(raw="Runbook\n\n" + sentence * 30)
    chunker = ParentChildChunker(parent=TokenChunker(chunk_size=2000, chunk_overlap=0))
    chunked = chunker.chunk_document(doc)

    assert len(chunked.parents) == 1
    model = model_token_chunker(128, 16).tokenizer
    header = "Travel Policy > Runbook | wiki | 2026-03-01\n"
    bodies = [c.text.removeprefix(header) for c in chunked.children]
    assert len(bodies) > 3
    assert all(len(model.encode(b)) <= 128 for b in bodies)
    # overlap: each child starts with the previous child's last sentence
    assert all(b.split(". ")[0] in prev for prev, b in zip(bodies, bodies[1:]))


def test_document_without_timestamp_has_empty_date():
    chunked = ParentChildChunker().chunk_document(_doc(ts=None))
    assert chunked.children[0].text.startswith("Travel Policy | wiki | \n")


def test_ocr_text_is_chunked_and_windowed_like_body_text():
    """Req 10.1: the text read from an image is searchable; a long OCR text is windowed so no parent or child
    passes its size (and none overflows the embedding model)."""
    doc = _doc()
    words = " ".join(f"Metric{i} rose by {i} percent." for i in range(300))
    doc.image_references[0].ocr_text = words
    parent_sizer, chunker = TokenChunker(chunk_size=512, chunk_overlap=0), ParentChildChunker()
    child_sizer = model_token_chunker(128, 16)

    chunked = chunker.chunk_document(doc)

    image = [p for p in chunked.parents if p.modality == ContentModality.IMAGE_DERIVED]
    assert len(image) > 1 and "Text in image: Metric0 rose" in image[0].text
    assert all(len(parent_sizer.tokenizer.encode(p.text)) <= 512 for p in image)
    kids = [c for c in chunked.children if c.parent.modality == ContentModality.IMAGE_DERIVED]
    assert len(kids) > len(image)
    assert all(len(child_sizer.tokenizer.encode(c.text.split("\n", 1)[1])) <= 128 for c in kids)
    assert [p.chunk_index for p in chunked.parents] == list(range(len(chunked.parents)))


def test_inline_image_data_is_never_chunked():
    """A data: URI is the image itself (kilobytes of base64); only fetchable URLs are worth a 'URL:' part."""
    doc = _doc(RAW.replace("https://img.test/form.png", "data:image/png;base64," + "iVBORw0KGgo" * 400))
    doc.image_references[0].ocr_text = "Total 412 USD"

    chunked = ParentChildChunker().chunk_document(doc)

    [image] = [p for p in chunked.parents if p.modality == ContentModality.IMAGE_DERIVED]
    assert image.text == "Image: Expense form screenshot | Text in image: Total 412 USD"
