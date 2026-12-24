"""Token-aware chunking preserving sentence boundaries, and the parent/child units production indexes."""
import functools
import re
from typing import Any

import tiktoken
from transformers import AutoTokenizer

from src.rag.config.settings import settings
from src.rag.models.schemas import ContentModality
from src.rag.models.documents import ChildChunk, ChunkedDocument, ChunkRecord, NormalizedDocument


class TokenChunker:
    """Chunks documents into token-bounded segments while strictly respecting sentence boundaries."""

    def __init__(
        self,
        encoding_name: str = "cl100k_base",
        chunk_size: int = settings.CHUNK_SIZE,
        chunk_overlap: int = settings.CHUNK_OVERLAP,
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.tokenizer = tiktoken.get_encoding(encoding_name)

    def split_into_sentences(self, text: str) -> list[str]:
        """Splits text into sentences while protecting abbreviations and numerical decimals."""
        if not text or not text.strip():
            return []

        t = text.strip()

        # 1. Protect decimal numbers (e.g. 3.14)
        t = re.sub(r"(?<=\d)\.(?=\d)", "__DOT__", t)

        # 2. Protect common abbreviations (e.g. Dr., Mr., Inc., etc.)
        t = re.sub(
            r"\b(Dr|Mr|Mrs|Ms|Prof|Inc|Corp|Ltd|Jr|Sr|vs|etc)\.",
            r"\1__DOT__",
            t,
            flags=re.IGNORECASE,
        )

        # 3. Protect dot sequences in initials and multi-dot acronyms (e.g. D.C., e.g., i.e., U.S.A., p.m., a.m.)
        t = re.sub(r"\b([A-Za-z])\.(?=[A-Za-z]\.|\s+[A-Z]|\s+[a-z])", r"\1__DOT__", t)
        t = re.sub(r"__DOT__([A-Za-z])\.", r"__DOT__\1__DOT__", t)

        # 4. Split on sentence terminal punctuations (. ! ?) OR line breaks (\n, \n\n)
        raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", t)

        # 5. Restore protected dots and filter empty sentences
        sentences = [s.replace("__DOT__", ".").strip() for s in raw_sentences if s.strip()]
        return sentences

    def _split_oversized_sentence(self, sentence: str) -> list[str]:
        """Gracefully splits an individual sentence exceeding chunk_size on clause or word boundaries."""
        # ponytail: hierarchical fallback: clause boundaries (;, :, ,) -> word boundaries -> token slice
        tokens = self.tokenizer.encode(sentence)
        if len(tokens) <= self.chunk_size:
            return [sentence]

        # Tier 1: Split along sub-clause punctuation (; , :)
        clauses = [c.strip() for c in re.split(r"(?<=[;:,])\s+", sentence) if c.strip()]
        if len(clauses) > 1:
            sub_units: list[str] = []
            for clause in clauses:
                if len(self.tokenizer.encode(clause)) > self.chunk_size:
                    sub_units.extend(self._split_by_words(clause))
                else:
                    sub_units.append(clause)
            return self._accumulate_sub_units(sub_units)

        # Tier 2: Split by word boundaries
        return self._accumulate_sub_units(self._split_by_words(sentence))

    def _split_by_words(self, text: str) -> list[str]:
        """Splits text by words and slices oversized single tokens."""
        words = text.split()
        sub_words: list[str] = []
        for word in words:
            word_tokens = self.tokenizer.encode(" " + word)
            if len(word_tokens) > self.chunk_size:
                # Tier 3: Unbreakable single token/word - slice directly by token window
                for i in range(0, len(word_tokens), self.chunk_size):
                    slice_tokens = word_tokens[i : i + self.chunk_size]
                    decoded = self.tokenizer.decode(slice_tokens).strip()
                    if decoded:
                        sub_words.append(decoded)
            else:
                sub_words.append(word)
        return sub_words

    def _accumulate_sub_units(self, units: list[str]) -> list[str]:
        """Greedily groups smaller sub-units into segments strictly <= chunk_size tokens."""
        result: list[str] = []
        current: list[str] = []
        for unit in units:
            candidate = " ".join(current + [unit]) if current else unit
            if len(self.tokenizer.encode(candidate)) <= self.chunk_size:
                current.append(unit)
            else:
                if current:
                    result.append(" ".join(current))
                    current = [unit]
                else:
                    result.append(unit)
                    current = []
        if current:
            result.append(" ".join(current))
        return result

    def windows(self, text: str) -> list[tuple[str, int, int]]:
        """Sentence-aligned windows of at most chunk_size tokens, with overlap: (text, char_offset, token_count)."""
        text = text.strip()
        if not text:
            return []
        total_tokens = len(self.tokenizer.encode(text))
        # Edge Case 1: Short text under chunk_size is exactly 1 window
        if total_tokens <= self.chunk_size:
            return [(text, 0, total_tokens)]

        # Split text into candidate sentences
        sentences: list[str] = []
        for s in self.split_into_sentences(text):
            if len(self.tokenizer.encode(s)) > self.chunk_size:
                sentences.extend(self._split_oversized_sentence(s))
            else:
                sentences.append(s)
        n_sentences = len(sentences)

        # Precompute sentence char offsets in text
        sentence_offsets: list[int] = []
        search_cursor = 0
        for s in sentences:
            idx = text.find(s, search_cursor)
            if idx != -1:
                sentence_offsets.append(idx)
                search_cursor = idx + len(s)
            else:
                sentence_offsets.append(search_cursor)

        result: list[tuple[str, int, int]] = []
        start_idx = 0
        while start_idx < n_sentences:
            end_idx = start_idx + 1

            # Expand window sentence-by-sentence while actual joined tokens <= chunk_size
            while end_idx <= n_sentences:
                candidate_tokens = len(self.tokenizer.encode(" ".join(sentences[start_idx:end_idx])))
                if candidate_tokens <= self.chunk_size:
                    end_idx += 1
                else:
                    end_idx -= 1
                    break

            if end_idx <= start_idx:
                end_idx = start_idx + 1

            chunk_text = " ".join(sentences[start_idx:end_idx])
            result.append((chunk_text, sentence_offsets[start_idx], len(self.tokenizer.encode(chunk_text))))

            if end_idx >= n_sentences:
                break

            # Overlap: repeat the window's trailing whole sentences that fit in chunk_overlap tokens (none at 0) and
            # still leave room for the next sentence, so no window is only a repeat.
            next_start = end_idx
            while next_start - 1 > start_idx:
                overlap_candidate = " ".join(sentences[next_start - 1 : end_idx])
                with_next = " ".join(sentences[next_start - 1 : end_idx + 1])
                if (len(self.tokenizer.encode(overlap_candidate)) <= self.chunk_overlap
                        and len(self.tokenizer.encode(with_next)) <= self.chunk_size):
                    next_start -= 1
                else:
                    break

            if next_start <= start_idx:
                next_start = start_idx + 1

            start_idx = next_start
        return result

    def image_chunks(self, doc: NormalizedDocument) -> list[ChunkRecord]:
        """IMAGE_DERIVED chunks per image reference (alt text, caption, context, text read from it, URL), windowed
        like body text so a long OCR text never passes chunk_size; ids and indexes are set by the caller."""
        chunks: list[ChunkRecord] = []
        for img in doc.image_references:
            img_parts = []
            if img.alt_text:
                img_parts.append(f"Image: {img.alt_text}")
            if img.caption:
                img_parts.append(f"Caption: {img.caption}")
            if img.surrounding_context:
                img_parts.append(f"Context: {img.surrounding_context}")
            if img.ocr_text:
                img_parts.append(f"Text in image: {img.ocr_text}")
            if img.url and not img.url.startswith("data:"):  # a data: URI is the image itself, base64 noise as text
                img_parts.append(f"URL: {img.url}")
            if not img_parts:
                continue
            char_offset = doc.body_text.find(img.alt_text) if img.alt_text else 0
            chunks.extend(
                ChunkRecord(
                    chunk_id="",  # set by the caller once its position is known
                    document_id=doc.document_id,
                    text=text,
                    modality=ContentModality.IMAGE_DERIVED,
                    chunk_index=0,
                    total_chunks=0,
                    char_offset=max(char_offset, 0),
                    token_count=tokens,
                )
                for text, _, tokens in self.windows(" | ".join(img_parts))
            )
        return chunks

    def chunk_document(self, doc: NormalizedDocument) -> list[ChunkRecord]:
        """Splits a NormalizedDocument into token-aware ChunkRecord items and image derived chunks."""
        all_chunks = [
            ChunkRecord(
                chunk_id=f"{doc.document_id}_chunk_{i}",
                document_id=doc.document_id,
                text=text,
                modality=ContentModality.TEXT,
                chunk_index=i,
                total_chunks=0,
                char_offset=offset,
                token_count=tokens,
            )
            for i, (text, offset, tokens) in enumerate(self.windows(doc.body_text))
        ]
        for img in self.image_chunks(doc):
            img.chunk_id = f"{doc.document_id}_img_{len(all_chunks)}"
            all_chunks.append(img)
        return _number(all_chunks)


def _number(chunks: list[ChunkRecord]) -> list[ChunkRecord]:
    for i, chunk in enumerate(chunks):
        chunk.chunk_index = i
        chunk.total_chunks = len(chunks)
    return chunks


class _ModelTokens:
    """TokenChunker's encode/decode interface backed by a Hugging Face tokenizer (no special tokens)."""

    def __init__(self, hf_tokenizer: Any):
        self._hf = hf_tokenizer

    def encode(self, text: str) -> list[int]:
        return self._hf.encode(text, add_special_tokens=False)

    def decode(self, ids: list[int]) -> str:
        return self._hf.decode(ids)


@functools.cache
def _model_tokenizer(model_name: str) -> _ModelTokens:
    return _ModelTokens(AutoTokenizer.from_pretrained(model_name))


def model_token_chunker(chunk_size: int, chunk_overlap: int, model_name: str = settings.EMBEDDING_MODEL) -> TokenChunker:
    """A TokenChunker counting the embedding model's own tokens, so no window can overflow the model."""
    chunker = TokenChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    chunker.tokenizer = _model_tokenizer(model_name)
    return chunker


def _header(doc: NormalizedDocument, heading: str) -> str:
    """Where a child comes from, in words a query may use: 'Title > Heading | source | date'."""
    where = f"{doc.title} > {heading}" if heading and heading != doc.title else doc.title
    date = doc.metadata.timestamp.date().isoformat() if doc.metadata.timestamp else ""
    return f"{where} | {doc.metadata.source_type.value} | {date}\n"


class ParentChildChunker:
    """Experiment D's retrieval units (docs/EXPERIMENTS.md), the production chunking.

    Parents are windows of one section: the chunk rows, and what search returns. Children are small windows inside
    one parent, prefixed with a contextual header: what is embedded, BM25-indexed and reranked. A narrow question
    matches a narrow child, and the answer comes back with its section around it.
    """

    def __init__(self, parent: TokenChunker | None = None, child: TokenChunker | None = None):
        self.parent = parent or TokenChunker(chunk_size=settings.CHUNK_SIZE, chunk_overlap=0)
        self.child = child or model_token_chunker(settings.CHILD_CHUNK_SIZE, settings.CHILD_CHUNK_OVERLAP)

    def chunk_document(self, doc: NormalizedDocument) -> ChunkedDocument:
        parents: list[ChunkRecord] = []
        headers: list[str] = []
        cursor = 0
        for section in doc.sections:
            start = doc.body_text.find(section.text, cursor)
            if start != -1:
                cursor = start + len(section.text)
            for text, offset, tokens in self.parent.windows(section.text):
                parents.append(ChunkRecord(
                    chunk_id=f"{doc.document_id}_chunk_{len(parents)}", document_id=doc.document_id, text=text,
                    chunk_index=0, total_chunks=0, char_offset=max(start, 0) + offset, token_count=tokens,
                ))
                headers.append(_header(doc, section.heading))
        for img in self.parent.image_chunks(doc):
            img.chunk_id = f"{doc.document_id}_img_{len(parents)}"
            parents.append(img)
            headers.append(_header(doc, ""))
        _number(parents)

        children = [
            ChildChunk(chunk_id=f"{p.chunk_id}_c{j}", parent=p, text=header + text)
            for p, header in zip(parents, headers)
            for j, (text, _, _) in enumerate(self.child.windows(p.text))
        ]
        return ChunkedDocument(parents=parents, children=children)
