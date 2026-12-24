"""Properties 11-13: embedding."""
import math
from unittest.mock import patch

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from src.rag.models.documents import ChildChunk, ChunkRecord, DocumentMetadata
from src.rag.models.schemas import SourceType
from src.rag.services.embedding import EmbeddingService
from tests.properties._support import FakeEncoder, words

_META = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="w")


def _children(texts: list[str]) -> list[ChildChunk]:
    parent = ChunkRecord(chunk_id="d_chunk_0", document_id="d", text="parent", chunk_index=0, total_chunks=1,
                         char_offset=0, token_count=1)
    return [ChildChunk(chunk_id=f"d_chunk_0_c{i}", parent=parent, text=t) for i, t in enumerate(texts)]


@given(n=st.integers(0, 120), failing=st.sets(st.integers(0, 119), max_size=6))
def test_p11_p13_batches_of_32_and_failures_skip_only_themselves(n, failing):
    """Property 11: encode never sees more than 32 texts, and every non-failing chunk gets a vector whatever the
    batch boundaries. Property 13: a failing subset loses only its own vectors, logged, and the rest stay aligned
    with their own chunk (BUG-010)."""
    texts = [f"chunk number {i} about topic{i}" for i in range(n)]
    bad = {texts[i] for i in failing if i < n}
    encoder = FakeEncoder(fails=lambda t: t in bad)
    with patch.object(EmbeddingService, "model", new=encoder), \
         patch("src.rag.services.embedding.logger") as log:
        records = EmbeddingService().embed_children(_children(texts), _META)

    assert all(size <= 32 for size in encoder.batches)
    assert [r.embedded_text for r in records] == [t for t in texts if t not in bad]
    for r in records:
        assert np.allclose(r.vector, FakeEncoder().encode([r.embedded_text])[0], atol=1e-6)
        assert r.chunk_id == f"d_chunk_0_c{texts.index(r.embedded_text)}"
    assert log.error.call_count == len(bad)


@settings(max_examples=10)
@given(st.lists(st.one_of(st.text(min_size=1, max_size=300), st.lists(words, min_size=1, max_size=200).map(" ".join)),
                min_size=1, max_size=6))
def test_p12_real_model_vectors_are_unit_length(texts):
    """Property 12: every vector from the real model (bge-small) has L2 norm 1 within 1e-6, for any text."""
    vectors = EmbeddingService().embed_texts(texts)

    assert len(vectors) == len(texts)
    assert all(abs(math.sqrt(sum(v * v for v in vec)) - 1.0) <= 1e-6 for vec in vectors)
