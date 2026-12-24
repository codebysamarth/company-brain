"""Properties 8-10 and 26: chunking.

Production parents use overlap 0 (docs/DECISIONS.md 2026-10-22), so the overlap half of Property 8 is asserted on
the configurable TokenChunker, the same class that sizes parents (cl100k) and children (bge tokens).
"""
from unittest.mock import patch

from hypothesis import assume, given
from hypothesis import strategies as st

from src.rag.models.documents import DocumentMetadata
from src.rag.models.schemas import ContentModality, SourceType
from src.rag.services.chunking import ParentChildChunker, TokenChunker
from src.rag.services.embedding import EmbeddingService
from src.rag.services.transformation import TransformationService
from tests.properties._support import FakeEncoder, words

sentence = st.lists(words, min_size=3, max_size=12).map(lambda w: " ".join(w).capitalize() + ".")
sentences = st.lists(sentence, min_size=1, max_size=60)


@given(sents=sentences, size=st.integers(40, 160), overlap_share=st.floats(0, 0.5))
def test_p8_p9_windows_respect_size_overlap_and_sentence_boundaries(sents, size, overlap_share):
    """Property 8: every window has <= chunk_size tokens, and adjacent windows share at most chunk_overlap tokens
    (and do share the last sentence when it fits in the overlap). Property 9: every window is whole sentences.
    Sentences here are shorter than chunk_size; a longer one must be split, which Property 9 cannot hold for."""
    overlap = int(size * overlap_share)
    chunker = TokenChunker(chunk_size=size, chunk_overlap=overlap)
    tokens = lambda text: len(chunker.tokenizer.encode(text))
    assume(all(tokens(s) <= size for s in sents))

    text = " ".join(sents)
    windows = chunker.windows(text)

    assert all(tokens(w) <= size for w, _, _ in windows)
    known = set(sents)
    assert all(s in known for w, _, _ in windows for s in chunker.split_into_sentences(w))  # Property 9
    for (a, a_at, _), (b, b_at, _) in zip(windows, windows[1:]):
        assert text[a_at:a_at + len(a)] == a and text[b_at:b_at + len(b)] == b
        shared = text[b_at:a_at + len(a)]  # what b repeats of a, by position (sentences may repeat)
        assert tokens(shared) <= overlap if shared.strip() else True
        a_sents, b_sents = chunker.split_into_sentences(a), chunker.split_into_sentences(b)
        assert len(b_sents) > (len(chunker.split_into_sentences(shared)) if shared.strip() else 0)  # something new
        next_new = b_sents[len(chunker.split_into_sentences(shared)) if shared.strip() else 0]
        if len(a_sents) > 1 and tokens(a_sents[-1]) <= overlap and tokens(f"{a_sents[-1]} {next_new}") <= size:
            assert shared.endswith(a_sents[-1])  # approximately the configured overlap: the last sentence that fits


def _document(sections: list[list[str]], images: list[str]):
    raw = "\n\n".join(f"Heading {i}\n\n" + " ".join(s) for i, s in enumerate(sections))
    raw += "".join(f"\n\n![{alt}](https://img.test/{n}.png)" for n, alt in enumerate(images))
    meta = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="w", title="Doc")
    return TransformationService().normalize_document("doc-7", raw, meta, "wiki:w")


@given(sections=st.lists(st.lists(sentence, min_size=1, max_size=40), min_size=1, max_size=4),
       images=st.lists(words, max_size=3, unique=True))
def test_p10_p26_chunk_metadata_and_modality(sections, images):
    """Property 10: chunk ids unique, all point at the document, chunk_index is 0..total-1 and total_chunks is the
    count. Property 26: image-derived chunks (and their embeddings) are IMAGE_DERIVED, every other one TEXT."""
    doc = _document(sections, images)

    chunked = ParentChildChunker().chunk_document(doc)
    with patch.object(EmbeddingService, "model", new=FakeEncoder()):
        embeddings = EmbeddingService().embed_children(chunked.children, doc.metadata)

    parents, n = chunked.parents, len(chunked.parents)
    assert len({p.chunk_id for p in parents}) == n and len({c.chunk_id for c in chunked.children}) == len(chunked.children)
    assert all(p.document_id == "doc-7" and p.total_chunks == n for p in parents)
    assert [p.chunk_index for p in parents] == list(range(n))
    image = [p for p in parents if p.modality == ContentModality.IMAGE_DERIVED]
    assert len(image) == len(images) and all("_img_" in p.chunk_id for p in image)
    assert all(p.modality == ContentModality.TEXT for p in parents if p not in image)
    by_id = {p.chunk_id: p for p in parents}
    assert len(embeddings) == len(chunked.children)
    assert all(e.modality == by_id[e.chunk_id.rsplit("_c", 1)[0]].modality for e in embeddings)
