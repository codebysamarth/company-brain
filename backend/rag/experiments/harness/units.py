"""Retrieval units per chunking strategy, all built with the production TokenChunker.

`prod` is the worker as deployed (tiktoken cl100k, CHUNK_SIZE/CHUNK_OVERLAP). Every other strategy swaps in the
embedding model's own tokenizer, so a chunk of N tokens is N model tokens and nothing is silently truncated (the
cl100k-sized production chunks can overflow bge's 512-token window).
"""
from dataclasses import dataclass

from experiments.harness.corpus import Doc
from src.rag.services.chunking import TokenChunker


@dataclass(frozen=True)
class Unit:
    uid: str
    doc: Doc
    text: str  # what is embedded, keyword-indexed and reranked (D: contextual header + child text)
    body: str  # what the answering LLM reads and what the gold quotes are matched against
    parent: "Unit | None" = None  # the section window a child chunk expands to (C, D)


class _ModelTokens:
    """TokenChunker's encode/decode interface backed by a Hugging Face tokenizer (no special tokens)."""

    def __init__(self, hf_tokenizer):
        self._hf = hf_tokenizer

    def encode(self, text: str) -> list[int]:
        return self._hf.encode(text, add_special_tokens=False)

    def decode(self, ids: list[int]) -> str:
        return self._hf.decode(ids)


def chunker(size: int, overlap: int, hf_tokenizer=None) -> TokenChunker:
    c = TokenChunker(chunk_size=size, chunk_overlap=overlap)
    if hf_tokenizer is not None:
        c.tokenizer = _ModelTokens(hf_tokenizer)
    return c


def flat_units(docs: list[Doc], c: TokenChunker) -> list[Unit]:
    """A, B, E: chunk each whole normalized document, exactly the worker's unit."""
    return [Unit(ch.chunk_id, d, ch.text, ch.text) for d in docs for ch in c.chunk_document(d.norm)]


def header(doc: Doc, heading: str) -> str:
    """D's contextual metadata: where the chunk comes from, in words the query may use."""
    where = f"{doc.title} > {heading}" if heading and heading != doc.title else doc.title
    return f"{where} | {doc.source_type} | {doc.date}\n"


def parent_child_units(docs: list[Doc], child: TokenChunker, parent: TokenChunker, with_header: bool) -> list[Unit]:
    """C, D: parents are structure sections (split to parent-size windows); children are small chunks inside one parent."""
    units = []
    for d in docs:
        for s in d.sections:
            section_doc = d.norm.model_copy(update={"document_id": s.sid, "body_text": s.text, "image_references": []})
            for p in parent.chunk_document(section_doc):
                p_unit = Unit(f"{p.chunk_id}", d, p.text, p.text)
                prefix = header(d, s.heading) if with_header else ""
                window = section_doc.model_copy(update={"document_id": p_unit.uid, "body_text": p.text})
                units += [Unit(ch.chunk_id, d, prefix + ch.text, ch.text, p_unit) for ch in child.chunk_document(window)]
    return units
