"""Shared ingestion for every experiment: the production extractor and cleaner, plus structure-aware sections.

The flat-chunk experiments (A, B, E) chunk `Doc.norm` exactly as the worker does. The parent/child experiments (C, D)
use `Doc.sections`: the raw content split at heading paragraphs (or email-thread message headers), each cleaned with the
same `clean_markdown` the worker uses, so a quote that appears in one appears in the other.
"""
import re
from dataclasses import dataclass

from experiments.dataset.corpus_v1 import documents
from src.rag.models.documents import NormalizedDocument
from src.rag.services.extraction import SourceExtractor
from src.rag.services.indexing import _normalize  # the worker's normalize stage; reused so experiments cannot drift
from src.rag.services.transformation import TransformationService


@dataclass(frozen=True)
class Section:
    sid: str  # passage id: "<source_document_id>#s<n>"
    heading: str
    text: str


@dataclass(frozen=True)
class Doc:
    doc_id: str  # source_document_id
    source_type: str
    title: str
    date: str
    acl: tuple[str, ...]
    norm: NormalizedDocument
    sections: tuple[Section, ...]


def _is_heading(paragraph: str) -> bool:
    """A one-line paragraph of at most 10 words with no closing punctuation: 'Code review', 'From: Grace Liu, 2026-10-06'."""
    p = paragraph.strip()
    return "\n" not in p and len(p.split()) <= 10 and not p.startswith("|") and p[-1] not in ".,:;!?"


def _sections(doc_id: str, raw: str) -> tuple[Section, ...]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    groups: list[tuple[str, list[str]]] = [("", [])]
    for i, p in enumerate(paragraphs):
        # A heading needs a body paragraph after it, so a trailing sign-off ("The People team") stays body text.
        if _is_heading(p) and i + 1 < len(paragraphs) and not _is_heading(paragraphs[i + 1]):
            groups.append((p.lstrip("# ").strip(), []))
        else:
            groups[-1][1].append(p)
    clean = TransformationService().clean_markdown
    texts = [(h, clean("\n\n".join(([h] if h else []) + body))) for h, body in groups if body]
    return tuple(Section(f"{doc_id}#s{n}", h, t) for n, (h, t) in enumerate(texts))


def load_corpus() -> list[Doc]:
    docs = []
    for payload in documents():
        text, meta = SourceExtractor.extract(payload["source_type"], payload)
        norm = _normalize(payload["source_document_id"], text, meta)
        docs.append(Doc(
            doc_id=payload["source_document_id"],
            source_type=payload["source_type"],
            title=norm.title,
            date=meta.timestamp.date().isoformat() if meta.timestamp else "",
            acl=tuple(payload["metadata"]["acl"]),
            norm=norm,
            sections=_sections(payload["source_document_id"], payload["content"]),
        ))
    return docs
