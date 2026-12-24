"""A folder of .md / .txt / .html files (a wiki export, a docs folder) -> one wiki document per file."""
from datetime import datetime, timezone
from pathlib import Path

from src.rag.models.api import DocumentSubmissionRequest
from src.rag.models.schemas import SourceType

SUFFIXES = {".md", ".markdown", ".txt", ".html", ".htm"}


def fetch_documents(folder: Path) -> list[DocumentSubmissionRequest]:
    docs = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES):
        content = path.read_text(encoding="utf-8", errors="replace")
        if not content.strip():
            continue
        docs.append(DocumentSubmissionRequest(
            source_type=SourceType.WIKI,
            source_document_id=path.relative_to(folder).as_posix(),  # stable across machines and re-syncs
            content=content,
            title=path.stem.replace("_", " ").replace("-", " "),
            timestamp=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
            metadata={"path": path.relative_to(folder).as_posix()},
        ))
    return docs
