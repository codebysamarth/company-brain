"""Data Transformation, Normalization, and Content Sanitization Service."""
import re
import hashlib
from bs4 import BeautifulSoup
from src.rag.models.documents import DocumentMetadata, DocumentSection, NormalizedDocument, ImageReference


def _is_heading(paragraph: str) -> bool:
    """A one-line paragraph of at most 10 words with no closing punctuation: 'Code review', 'From: Grace Liu, 2026-10-06'."""
    p = paragraph.strip()
    return "\n" not in p and len(p.split()) <= 10 and not p.startswith("|") and p[-1] not in ".,:;!?"


class TransformationService:
    """Sanitizes raw source content, strips markup, extracts multimodal references, and computes SHA-256 hashes."""

    # Common boilerplate tags to remove during HTML sanitization
    BOILERPLATE_TAGS = [
        "script",
        "style",
        "nav",
        "header",
        "footer",
        "aside",
        "svg",
        "form",
        "noscript",
        "iframe",
    ]

    def clean_html(self, raw_html: str) -> tuple[str, list[ImageReference]]:
        """Parses HTML, strips unwanted elements, extracts image references, and returns normalized plaintext."""
        if not raw_html or not raw_html.strip():
            return "", []

        soup = BeautifulSoup(raw_html.replace("\x00", ""), "html.parser")  # Postgres text cannot hold NUL

        # 1. Extract multimodal images before decomposing containers
        images: list[ImageReference] = []
        for img in soup.find_all("img"):
            src = img.get("src")
            alt = img.get("alt")
            title = img.get("title")

            # Check for figcaption inside figure parent
            caption = title
            figure = img.find_parent("figure")
            if figure:
                figcaption = figure.find("figcaption")
                if figcaption:
                    caption = figcaption.get_text(strip=True)

            # Surrounding context: parent paragraph or container text
            surrounding_context = None
            parent = img.find_parent(["p", "div", "section", "article"])
            if parent:
                # ponytail: extracting immediate parent text as surrounding context without recursing into full document
                surrounding_context = " ".join(parent.get_text(separator=" ", strip=True).split())

            images.append(
                ImageReference(
                    url=src,
                    alt_text=alt,
                    caption=caption,
                    surrounding_context=surrounding_context,
                )
            )

        # 2. Decompose boilerplate elements
        for tag in self.BOILERPLATE_TAGS:
            for el in soup.find_all(tag):
                el.decompose()

        # 3. Extract clean plaintext with normalized spacing
        text = soup.get_text(separator=" ", strip=True)
        cleaned_text = " ".join(text.split())

        return cleaned_text, images

    def clean_markdown(self, raw_markdown: str) -> str:
        """Strips markdown syntax delimiters and formats into clean plain text."""
        if not raw_markdown or not raw_markdown.strip():
            return ""

        text = raw_markdown.replace("\x00", "")  # Postgres text cannot hold NUL

        # Remove repetitive horizontal rules (---, ***, ___)
        text = re.sub(r"^[ \t]*[-*_]{3,}[ \t]*$", "", text, flags=re.MULTILINE)

        # Strip markdown headings (e.g. "# Heading" -> "Heading")
        text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)

        # Strip wiki/obsidian image embeds ![[image.jpg]] or ![[image.jpg|alt]]
        text = re.sub(r"!\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", "", text)

        # Convert standard images ![alt](url) -> alt
        text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)

        # Convert markdown links [text](url) -> text
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)

        # Strip inline HTML tags (e.g. <mark style="...">, <span>, <br>, <b>, etc.) while preserving inner text
        text = re.sub(r"<[^>]+>", "", text)

        # Strip bold/italic markers (*, **, _, __)
        text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
        text = re.sub(r"(\*|_)(.*?)\1", r"\2", text)

        # Strip inline code backticks (`code` -> code)
        text = re.sub(r"`([^`]+)`", r"\1", text)

        # Strip blockquotes (> Quote -> Quote)
        text = re.sub(r"^[ \t]*>\s?", "", text, flags=re.MULTILINE)

        # Strip list markers and bullet symbols (* Item, - Item, • Item, 1. Item)
        text = re.sub(r"^[ \t]*[•▪▫◦‣\*\-\+]\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"^[ \t]*\d+\.\s+", "", text, flags=re.MULTILINE)

        # Strip fenced code block delimiters (```python -> "")
        text = re.sub(r"^```[a-zA-Z0-9_-]*$", "", text, flags=re.MULTILINE)

        # Normalize multiple spaces and empty lines
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        cleaned_text = "\n".join(lines)

        return cleaned_text

    def compute_content_hash(self, text: str) -> str:
        """Computes deterministic SHA-256 hex digest for document deduplication and change detection."""
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def content_hash(self, raw_content: str) -> str:
        """Dedup key stored in documents.raw_content_hash: hash of the submitted text after cleaning.

        Hashes the raw submission, not extractor output, so source-specific wrappers (e.g. the wiki
        title heading) don't stop identical text from matching across source types.
        """
        body = self.clean_html(raw_content)[0] if self._is_html(raw_content) else self.clean_markdown(raw_content)
        return self.compute_content_hash(body)

    def sections(self, raw_markdown: str) -> list[DocumentSection]:
        """Split raw text at heading paragraphs (markdown headings, short title lines, email-thread message headers).

        Each section is cleaned like the body, so its text appears in body_text. Same rules experiment D measured.
        """
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw_markdown) if p.strip()]
        groups: list[tuple[str, list[str]]] = [("", [])]
        for i, p in enumerate(paragraphs):
            # A heading needs a body paragraph after it, so a trailing sign-off ("The People team") stays body text.
            if _is_heading(p) and i + 1 < len(paragraphs) and not _is_heading(paragraphs[i + 1]):
                groups.append((p.lstrip("# ").strip(), []))
            else:
                groups[-1][1].append(p)
        cleaned = ((h, self.clean_markdown("\n\n".join(([h] if h else []) + body))) for h, body in groups if body)
        return [DocumentSection(heading=h, text=t) for h, t in cleaned if t]

    @staticmethod
    def _markdown_images(raw: str) -> list[ImageReference]:
        """`![alt](url "title")` (the title is the caption) and wiki embeds `![[file.png|alt]]`."""
        images = [
            ImageReference(url=m.group(2), alt_text=m.group(1) or None, caption=m.group(3))
            for m in re.finditer(r'!\[([^\]]*)\]\((\S+?)(?:\s+"([^"]*)")?\)', raw)
        ]
        images += [
            ImageReference(url=m.group(1).strip(), alt_text=(m.group(2) or m.group(1)).strip())
            for m in re.finditer(r"!\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", raw)
        ]
        return images

    @staticmethod
    def _with_structured_images(found: list[ImageReference], metadata: DocumentMetadata) -> list[ImageReference]:
        """Body refs completed by the structured `metadata.images` list sources send (alt text, caption, surrounding
        context), matched by url; refs only in metadata are added (Req 10.1). One ref per url."""
        by_url = {ref.url: ref for ref in found}
        for raw in metadata.extra.get("images") or []:
            if not isinstance(raw, dict):
                continue
            given = ImageReference.model_validate(raw)
            known = by_url.get(given.url)
            by_url[given.url] = known.model_copy(update=given.model_dump(exclude_none=True)) if known else given
        return list(by_url.values())

    @staticmethod
    def _is_html(raw_content: str) -> bool:
        lowered = raw_content.lower()
        return any(tag in lowered for tag in ("<html", "<body", "<div", "<p>"))

    def normalize_document(
        self,
        doc_id: str,
        raw_content: str,
        metadata: DocumentMetadata,
        source_ref: str,
        title: str | None = None,
    ) -> NormalizedDocument:
        """Cleans raw text/HTML/Markdown, extracts images, calculates content hash, and produces a NormalizedDocument."""
        if self._is_html(raw_content):
            body_text, images = self.clean_html(raw_content)
            # ponytail: HTML is flattened to one line, so it is one section; children still give precise matches.
            sections = [DocumentSection(heading="", text=body_text)] if body_text else []
        else:
            body_text = self.clean_markdown(raw_content)
            sections = self.sections(raw_content)
            images = self._markdown_images(raw_content)
        images = self._with_structured_images(images, metadata)

        doc_title = (title or metadata.title or "").replace("\x00", "")
        if not doc_title:
            # ponytail: fallback to first non-empty line or default title
            lines = [l.strip() for l in body_text.splitlines() if l.strip()]
            doc_title = lines[0][:80] if lines else "Untitled Document"

        content_hash = self.compute_content_hash(body_text)

        return NormalizedDocument(
            document_id=doc_id,
            title=doc_title,
            body_text=body_text,
            metadata=metadata,
            source_reference=source_ref,
            raw_content_hash=content_hash,
            image_references=images,
            sections=sections,
        )
