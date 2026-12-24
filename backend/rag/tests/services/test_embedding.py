"""Tests for EmbeddingService (Sprint 4)."""
import logging
import math
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.rag.config.settings import Settings, settings
from src.rag.models.documents import ChildChunk, ChunkRecord, DocumentMetadata, EmbeddingRecord
from src.rag.models.schemas import ContentModality, SourceType
from src.rag.services.embedding import EmbeddingService


@pytest.fixture
def sample_metadata():
    return DocumentMetadata(
        source_type=SourceType.WIKI,
        source_document_id="wiki-001",
        author="alice@example.com",
        timestamp=datetime(2026, 9, 28, tzinfo=timezone.utc),
        title="Corporate Policy",
    )


@pytest.fixture
def sample_chunks():
    return [
        ChunkRecord(
            chunk_id="doc-1_chunk_0",
            document_id="doc-1",
            text="First chunk about corporate knowledge management.",
            modality=ContentModality.TEXT,
            chunk_index=0,
            total_chunks=2,
            char_offset=0,
            token_count=8,
        ),
        ChunkRecord(
            chunk_id="doc-1_chunk_1",
            document_id="doc-1",
            text="Second chunk covers vector search and embeddings.",
            modality=ContentModality.TEXT,
            chunk_index=1,
            total_chunks=2,
            char_offset=50,
            token_count=9,
        ),
    ]


@pytest.fixture
def sample_children(sample_chunks):
    return [ChildChunk(chunk_id=f"{c.chunk_id}_c0", parent=c, text=f"Corporate Policy | wiki | 2026-09-28\n{c.text}")
            for c in sample_chunks]


def test_embed_texts_empty():
    service = EmbeddingService()
    assert service.embed_texts([]) == []


def test_embed_texts_dimension_and_unit_norm():
    service = EmbeddingService()
    vectors = service.embed_texts(
        ["Enterprise RAG ingestion pipeline.", "Qdrant vector database integration."]
    )
    assert len(vectors) == 2
    for vector in vectors:
        assert len(vector) == 384
        norm = math.sqrt(sum(v * v for v in vector))
        assert abs(norm - 1.0) < 1e-5


def test_embed_texts_batches_up_to_32():
    service = EmbeddingService()
    texts = [f"Sample sentence number {i} for batching." for i in range(33)]
    mock_model = MagicMock()
    mock_model.encode.side_effect = [
        np.ones((32, 384)) / math.sqrt(384),
        np.ones((1, 384)) / math.sqrt(384),
    ]
    service._model = mock_model

    vectors = service.embed_texts(texts, batch_size=32)

    assert len(vectors) == 33
    assert mock_model.encode.call_count == 2
    first_batch = mock_model.encode.call_args_list[0].args[0]
    second_batch = mock_model.encode.call_args_list[1].args[0]
    assert len(first_batch) == 32
    assert len(second_batch) == 1


def test_embed_texts_batch_fallback_on_runtime_error(caplog):
    service = EmbeddingService()
    good_vector = np.array([1.0, 0.0] + [0.0] * 382)
    mock_model = MagicMock()
    mock_model.encode.side_effect = [
        RuntimeError("OOM"),
        np.array([good_vector]),
        np.array([good_vector]),
    ]
    service._model = mock_model

    with caplog.at_level(logging.WARNING):
        vectors = service.embed_texts(["bad batch", "good chunk"])

    assert len(vectors) == 2
    assert mock_model.encode.call_count == 3


def test_embed_texts_skips_irrecoverable_chunks(caplog):
    service = EmbeddingService()
    good_vector = np.array([1.0, 0.0] + [0.0] * 382)
    mock_model = MagicMock()
    mock_model.encode.side_effect = [
        RuntimeError("OOM"),
        RuntimeError("corrupt"),
        np.array([good_vector]),
    ]
    service._model = mock_model

    with caplog.at_level(logging.ERROR):
        vectors = service.embed_texts(["bad", "good"])

    assert len(vectors) == 1


def test_embed_children_drops_only_the_failed_child_and_keeps_vectors_aligned(sample_children, sample_metadata):
    """BUG-010 / Property 13: a child after a skipped one must get its own vector, not its neighbour's."""
    service = EmbeddingService()
    second = np.array([0.0, 1.0] + [0.0] * 382)
    mock_model = MagicMock()
    mock_model.encode.side_effect = [RuntimeError("OOM"), RuntimeError("corrupt"), np.array([second])]
    mock_model.max_seq_length = 512
    mock_model.tokenizer.return_value = {"input_ids": [[1], [1]]}
    service._model = mock_model

    records = service.embed_children(sample_children, sample_metadata)

    assert [r.chunk_id for r in records] == [sample_children[1].chunk_id]
    assert records[0].vector == second.tolist()


def test_reembed_drops_only_the_failed_record_and_keeps_vectors_aligned(sample_children, sample_metadata):
    service = EmbeddingService()
    records = service.embed_children(sample_children, sample_metadata)
    second = np.array([0.0, 1.0] + [0.0] * 382)
    mock_model = MagicMock()
    mock_model.encode.side_effect = [RuntimeError("OOM"), RuntimeError("corrupt"), np.array([second])]
    mock_model.max_seq_length = 512
    mock_model.tokenizer.return_value = {"input_ids": [[1], [1]]}
    service._model = mock_model

    reembedded = service.reembed(records)

    assert [r.chunk_id for r in reembedded] == [records[1].chunk_id]
    assert reembedded[0].vector == second.tolist()


def test_embed_children_returns_one_record_per_child_with_its_parent(sample_children, sample_metadata):
    service = EmbeddingService()
    records = service.embed_children(sample_children, sample_metadata)

    assert len(records) == 2
    assert all(isinstance(r, EmbeddingRecord) for r in records)
    for record, child in zip(records, sample_children):
        chunk = child.parent
        assert record.chunk_id == child.chunk_id
        assert record.document_id == chunk.document_id
        assert record.chunk_index == chunk.chunk_index
        assert record.total_chunks == chunk.total_chunks
        assert record.modality == chunk.modality
        assert record.metadata == sample_metadata
        assert record.chunk_text == chunk.text
        assert record.embedded_text == child.text
        assert record.embedding_model == settings.EMBEDDING_MODEL
        assert len(record.vector) == 384
        norm = math.sqrt(sum(v * v for v in record.vector))
        assert abs(norm - 1.0) < 1e-5


def test_model_lazy_load():
    service = EmbeddingService()
    assert service._model is None
    with patch("src.rag.services.embedding.SentenceTransformer") as mock_st:
        mock_st.return_value = MagicMock()
        mock_st.return_value.encode.return_value = np.ones((1, 384)) / math.sqrt(384)
        service.embed_texts(["lazy load check"])
        mock_st.assert_called_once_with(settings.EMBEDDING_MODEL)


# --- BUG-008: real model, so these check the actual tokenizer and window, not a mock --------------------------------

def _window_texts(service: EmbeddingService, extra_words: int) -> tuple[str, str]:
    """Two texts that differ only in the last word, sized to fill the model window plus `extra_words` past it."""
    budget = service.model.max_seq_length - service.model.tokenizer.num_special_tokens_to_add()
    filler = ("the quick brown fox jumps over the lazy dog " * 100).split()[: budget - 1 + extra_words]
    return " ".join(filler + ["money"]), " ".join(filler + ["storm"])


def test_configured_model_is_bge_small_with_384_dims_and_a_512_token_window():
    model = EmbeddingService().model

    assert Settings.model_fields["EMBEDDING_MODEL"].default == "BAAI/bge-small-en-v1.5"
    assert model.get_sentence_embedding_dimension() == 384
    # 512 includes [CLS] and [SEP]; it is also the hard positional limit, so it cannot be raised.
    assert model.max_seq_length == model[0].auto_model.config.max_position_embeddings == 512


def test_last_token_of_a_full_512_token_window_is_embedded():
    service = EmbeddingService()
    a, b = _window_texts(service, extra_words=0)
    assert len(service.model.tokenizer(a)["input_ids"]) == len(service.model.tokenizer(b)["input_ids"]) == 512

    va, vb = service.embed_texts([a, b])

    # one word in 510 moves the vector only slightly (~5e-5), but past float noise; truncated pairs match to 1e-6
    assert np.dot(va, vb) < 1 - 1e-6


def test_tokens_past_the_window_are_dropped_and_logged(caplog):
    service = EmbeddingService()
    a, b = _window_texts(service, extra_words=1)  # the differing word is token 512 of content: past the window

    with caplog.at_level(logging.WARNING):
        va, vb = service.embed_texts([a, b])

    assert np.allclose(va, vb, atol=1e-6)
    assert "2 of 2 texts exceed" in caplog.text


# --- query instruction: bge is trained with it on the query side only (docs/ACCURACY.md plan #1) ---------------------

def _mocked_service(model_name: str) -> EmbeddingService:
    service = EmbeddingService(model_name)
    service._model = MagicMock()
    service._model.encode.return_value = np.ones((1, 384)) / math.sqrt(384)
    return service


def test_embed_query_prepends_the_bge_query_instruction():
    service = _mocked_service("BAAI/bge-small-en-v1.5")

    service.embed_query("where is the status page?")

    assert service._model.encode.call_args.args[0] == [
        "Represent this sentence for searching relevant passages: where is the status page?"
    ]


def test_embed_query_leaves_the_query_alone_for_a_model_without_an_instruction():
    service = _mocked_service("all-MiniLM-L6-v2")

    service.embed_query("where is the status page?")

    assert service._model.encode.call_args.args[0] == ["where is the status page?"]


def test_children_are_embedded_with_their_header_and_without_the_query_instruction(sample_children, sample_metadata):
    service = _mocked_service("BAAI/bge-small-en-v1.5")
    service._model.encode.return_value = np.ones((2, 384)) / math.sqrt(384)

    service.embed_children(sample_children, sample_metadata)

    assert service._model.encode.call_args.args[0] == [child.text for child in sample_children]
