"""Sentence-transformers batch embedding service with L2 normalization."""
import logging
from typing import Any

import numpy as np

from sentence_transformers import SentenceTransformer

from src.rag.config.settings import settings
from src.rag.models.documents import ChildChunk, DocumentMetadata, EmbeddingRecord

logger = logging.getLogger(__name__)


_MODEL_CACHE: dict[str, Any] = {}

# Instruction the model was trained with on the query side only; passages are embedded as-is. Keyed by model so a
# rollback to a model without one (MiniLM) does not inherit it. bge: +2 top-1 on the eval (docs/ACCURACY.md).
_QUERY_INSTRUCTIONS = {"BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: "}


def load_model(model_class: Any, model_name: str) -> Any:
    """Load once per process (a load costs seconds); skipped when the class is a test mock, so patches take effect."""
    is_mocked = hasattr(model_class, "_mock_return_value") or model_class.__class__.__name__ == "MagicMock"
    if is_mocked:
        return model_class(model_name)
    if model_name not in _MODEL_CACHE:
        _MODEL_CACHE[model_name] = model_class(model_name)
    return _MODEL_CACHE[model_name]


class EmbeddingService:
    """Generates normalized 384-dim embeddings via lazy-loaded SentenceTransformer."""

    def __init__(self, model_name: str = settings.EMBEDDING_MODEL):
        self._model_name = model_name
        self._model: Any = None

    @property
    def model(self) -> Any:
        if self._model is None:
            self._model = load_model(SentenceTransformer, self._model_name)
        return self._model

    def embed_query(self, query: str) -> list[float]:
        """A search query's vector. Use this, not embed_texts, for queries: it adds the model's query instruction."""
        return self.embed_texts([_QUERY_INSTRUCTIONS.get(self._model_name, "") + query])[0]

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        """Unit-length vectors of the texts that embedded. A failed text is skipped, so this can be shorter than
        `texts`: never zip the result with its inputs (BUG-010)."""
        return list(self._embed_by_position(texts, batch_size).values())

    def _embed_by_position(self, texts: list[str], batch_size: int = 32) -> dict[int, list[float]]:
        """{index in texts: vector} in batches of batch_size; a failed batch falls back to one text at a time, and a
        text that fails alone is logged and left out (Req 5.4)."""
        vectors: dict[int, list[float]] = {}
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            self._warn_on_truncation(batch)
            try:
                encoded = self.model.encode(batch, normalize_embeddings=True)
                vectors.update(enumerate(self._to_vector_list(encoded), start=start))
            except RuntimeError as exc:
                logger.warning("Batch embedding failed (%s); falling back to per-chunk.", exc)
                for i, text in enumerate(batch, start=start):
                    try:
                        vectors[i] = self._to_vector_list(self.model.encode([text], normalize_embeddings=True))[0]
                    except RuntimeError as chunk_exc:
                        logger.error("Skipping irrecoverable chunk %d: %s", i, chunk_exc)
        return vectors

    def embed_children(self, children: list[ChildChunk], metadata: DocumentMetadata) -> list[EmbeddingRecord]:
        """One record per child chunk: the child's header + text is embedded, its parent's text is what search returns.

        A child that fails to embed gets no record (Req 5.4).
        """
        vectors = self._embed_by_position([child.text for child in children])
        return [
            EmbeddingRecord(
                chunk_id=child.chunk_id,
                document_id=child.parent.document_id,
                chunk_text=child.parent.text,
                embedded_text=child.text,
                vector=vector,
                metadata=metadata,
                modality=child.parent.modality,
                chunk_index=child.parent.chunk_index,
                total_chunks=child.parent.total_chunks,
                embedding_model=self._model_name,
            )
            for i, child in enumerate(children)
            if (vector := vectors.get(i)) is not None
        ]

    def reembed(self, records: list[EmbeddingRecord]) -> list[EmbeddingRecord]:
        """Same points (ids, texts, metadata), vectors from this service's model. For embedding-model migrations."""
        vectors = self._embed_by_position([record.embedded_text for record in records])
        return [
            record.model_copy(update={"vector": vector, "embedding_model": self._model_name})
            for i, record in enumerate(records)
            if (vector := vectors.get(i)) is not None
        ]

    def _warn_on_truncation(self, texts: list[str]) -> None:
        """The model drops every token past max_seq_length without a word; make that visible.

        Children are sized in the model's own tokens, so only an oversized query or a direct embed_texts call can
        overflow the window now.
        """
        limit = self.model.max_seq_length
        lengths = [len(ids) for ids in self.model.tokenizer(texts, verbose=False)["input_ids"]]
        over = [n for n in lengths if n > limit]
        if over:
            logger.warning(
                "%d of %d texts exceed %s max_seq_length=%d (longest %d tokens); their tails are not embedded.",
                len(over), len(texts), self._model_name, limit, max(over),
            )

    @staticmethod
    def _to_vector_list(encoded: np.ndarray) -> list[list[float]]:
        if encoded.ndim == 1:
            return [encoded.tolist()]
        return [row.tolist() for row in encoded]
