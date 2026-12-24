"""Helpers shared by the property tests: a fresh store per example, and a fast deterministic embedding model."""
import hashlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import numpy as np
from hypothesis import strategies as st
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.rag.db.models import Base
from src.rag.services.vector_store import QdrantVectorStore

# Plain ASCII words: what the properties are about is structure, not Unicode handling.
words = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=3, max_size=10)
ids = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", min_size=1, max_size=24)


@contextmanager
def fresh_db() -> Iterator[Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def fresh_store(name: str = "props") -> QdrantVectorStore:
    store = QdrantVectorStore(client=QdrantClient(location=":memory:"), collection_name=name)
    store.init_collection()
    return store


class FakeEncoder:
    """SentenceTransformer stand-in: hashed bag of words, unit length, 384 dims. Records each batch's size and
    raises RuntimeError (like a real encode failure) for any batch holding a text `fails` accepts."""

    max_seq_length = 512

    def __init__(self, fails: Callable[[str], bool] = lambda _: False):
        self.fails = fails
        self.batches: list[int] = []

    def tokenizer(self, texts: list[str], verbose: bool = False) -> dict:
        return {"input_ids": [t.split() for t in texts]}

    def encode(self, texts: list[str], normalize_embeddings: bool = True) -> np.ndarray:
        self.batches.append(len(texts))
        if any(self.fails(t) for t in texts):
            raise RuntimeError("encode failed")
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in text.lower().split() or ["<empty>"]:
                out[i, int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1.0
        return out / np.linalg.norm(out, axis=1, keepdims=True)
