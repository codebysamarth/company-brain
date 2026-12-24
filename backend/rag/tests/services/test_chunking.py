"""Tests for TokenChunker (Sprint 3: Checkpoint A)."""
import pytest
from datetime import datetime, timezone
from src.rag.models.schemas import SourceType, ContentModality
from src.rag.models.documents import DocumentMetadata, NormalizedDocument, ImageReference, ChunkRecord
from src.rag.services.chunking import TokenChunker


@pytest.fixture
def chunker():
    return TokenChunker(chunk_size=512, chunk_overlap=50)


def test_split_into_sentences_preserves_abbreviations(chunker):
    text = "Dr. Smith visited Washington D.C. yesterday. He met with Apple Inc. executives at 3.14 p.m. e.g. for a partnership discussion. The meeting ended well."
    sentences = chunker.split_into_sentences(text)
    assert len(sentences) == 3
    assert "Dr. Smith visited Washington D.C. yesterday." == sentences[0]
    assert "He met with Apple Inc. executives at 3.14 p.m. e.g. for a partnership discussion." == sentences[1]
    assert "The meeting ended well." == sentences[2]


def test_chunk_short_document(chunker):
    metadata = DocumentMetadata(
        source_type=SourceType.EMAIL,
        source_document_id="email-001",
        author="alice@example.com",
    )
    doc = NormalizedDocument(
        document_id="doc-short-1",
        title="Quick Update",
        body_text="This is a short email. It has two sentences and under fifty tokens.",
        metadata=metadata,
        source_reference="email://001",
        raw_content_hash="dummyhash",
        image_references=[],
    )
    chunks = chunker.chunk_document(doc)
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.chunk_id == "doc-short-1_chunk_0"
    assert chunk.document_id == "doc-short-1"
    assert chunk.chunk_index == 0
    assert chunk.total_chunks == 1
    assert chunk.char_offset == 0
    assert chunk.modality == ContentModality.TEXT
    assert chunk.token_count > 0
    assert chunk.token_count <= 512
    assert "This is a short email." in chunk.text


def test_chunk_long_document_preserves_sentence_boundaries(chunker):
    metadata = DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-large",
    )
    # Generate 50 sentences, each ~20-30 tokens
    sentences = [
        f"This is sentence number {i} containing corporate knowledge and detailed technical documentation."
        for i in range(1, 60)
    ]
    full_text = " ".join(sentences)
    doc = NormalizedDocument(
        document_id="doc-large-1",
        title="Comprehensive Tech Doc",
        body_text=full_text,
        metadata=metadata,
        source_reference="wiki://large",
        raw_content_hash="dummyhash",
        image_references=[],
    )
    chunks = chunker.chunk_document(doc)
    assert len(chunks) > 1
    
    for i, c in enumerate(chunks):
        assert c.chunk_index == i
        assert c.total_chunks == len(chunks)
        assert c.token_count <= 512
        # Check sentence boundary preservation: chunk should start with "This is sentence"
        assert c.text.startswith("This is sentence")
        assert c.text.endswith(".")
        assert c.modality == ContentModality.TEXT


def test_chunk_oversized_sentence(chunker):
    # A single sentence with > 512 tokens
    long_sentence = "Corporate policy statement requires all employees to review " * 70 + "immediately."
    metadata = DocumentMetadata(
        source_type=SourceType.TICKETING,
        source_document_id="ticket-oversized",
    )
    doc = NormalizedDocument(
        document_id="doc-oversized-1",
        title="Oversized Ticket",
        body_text=long_sentence,
        metadata=metadata,
        source_reference="ticket://oversized",
        raw_content_hash="dummyhash",
        image_references=[],
    )
    chunks = chunker.chunk_document(doc)
    assert len(chunks) > 1
    for c in chunks:
        assert c.token_count <= 512


def test_chunk_with_multimodal_images(chunker):
    metadata = DocumentMetadata(
        source_type=SourceType.MESSAGING,
        source_document_id="slack-msg-01",
    )
    images = [
        ImageReference(
            url="https://img.corp/diagram.png",
            alt_text="Cluster Network Topology",
            caption="Network topology diagram showing 5 ingress nodes.",
            surrounding_context="Please review the network routing setup attached below.",
        )
    ]
    doc = NormalizedDocument(
        document_id="doc-multi-1",
        title="Slack Network Thread",
        body_text="Please review the network routing setup attached below.",
        metadata=metadata,
        source_reference="slack://channel/ts",
        raw_content_hash="dummyhash",
        image_references=images,
    )
    chunks = chunker.chunk_document(doc)
    # Expect 1 text chunk + 1 image derived chunk
    assert len(chunks) == 2
    
    text_chunk = chunks[0]
    assert text_chunk.modality == ContentModality.TEXT
    assert text_chunk.chunk_index == 0
    assert text_chunk.total_chunks == 2
    
    img_chunk = chunks[1]
    assert img_chunk.modality == ContentModality.IMAGE_DERIVED
    assert img_chunk.chunk_index == 1
    assert img_chunk.total_chunks == 2
    assert "Cluster Network Topology" in img_chunk.text
    assert "diagram showing 5 ingress nodes" in img_chunk.text


def test_chunk_markdown_without_periods_splits_on_newlines(chunker):
    # Text with 100 bullet items without any periods
    lines = [f"Item {i}: Attitude direction and orientation control mechanism" for i in range(1, 100)]
    full_text = "\n".join(lines)
    metadata = DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-bullets",
    )
    doc = NormalizedDocument(
        document_id="doc-bullets-1",
        title="Bullet List Without Periods",
        body_text=full_text,
        metadata=metadata,
        source_reference="wiki://bullets",
        raw_content_hash="dummyhash",
        image_references=[],
    )
    chunks = chunker.chunk_document(doc)
    assert len(chunks) > 1
    for c in chunks:
        assert c.token_count <= 512


def test_oversized_sentence_hierarchical_clause_fallback(chunker):
    # A single continuous sentence with clauses separated by semicolons and commas exceeding 1000 tokens
    clause = "the satellite rotated along the pitch axis, maintaining orientation with MPU6050 sensors; "
    huge_sentence = "Initially " + (clause * 80) + "finally achieving stability."
    metadata = DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-clauses",
    )
    doc = NormalizedDocument(
        document_id="doc-clauses-1",
        title="Clauses Document",
        body_text=huge_sentence,
        metadata=metadata,
        source_reference="wiki://clauses",
        raw_content_hash="dummyhash",
        image_references=[],
    )
    chunks = chunker.chunk_document(doc)
    assert len(chunks) > 1
    for c in chunks:
        assert c.token_count <= 512



def test_overlap_never_exceeds_chunk_overlap_and_zero_means_none():
    """BUG-016 (found by Property 8): the rewind started one sentence back, so every window repeated the previous
    window's last sentence, even with chunk_overlap=0 or a last sentence longer than the overlap."""
    sents = ["Alpha beta gamma.", "Delta epsilon zeta.", "Eta theta iota kappa lambda mu nu xi omicron pi rho sigma."]
    text = " ".join(sents)

    assert [w for w, _, _ in TokenChunker(chunk_size=20, chunk_overlap=0).windows(text)] == [
        "Alpha beta gamma. Delta epsilon zeta.", sents[2]]
    # the last sentence (5 tokens) fits a 6-token overlap and is repeated; nothing more is
    windows = [w for w, _, _ in TokenChunker(chunk_size=24, chunk_overlap=6).windows(text)]
    assert windows == ["Alpha beta gamma. Delta epsilon zeta.", "Delta epsilon zeta. " + sents[2]]
    # an overlap that leaves no room for the next sentence is dropped: no window is only a repeat
    assert [w for w, _, _ in TokenChunker(chunk_size=20, chunk_overlap=6).windows(text)] == [
        "Alpha beta gamma. Delta epsilon zeta.", sents[2]]
