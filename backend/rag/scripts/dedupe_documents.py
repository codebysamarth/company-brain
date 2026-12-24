"""One-off: re-key documents.raw_content_hash to the content-only dedup hash, then delete duplicate copies.

Dry run by default (prints every decision); --apply writes. Back up Postgres and Qdrant first (docs/BUGS.md BUG-005).
Run before `alembic upgrade head` (0002 makes the hash unique and fails while duplicates exist).

    .venv/Scripts/python.exe scripts/dedupe_documents.py [--apply]
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.rag.db.models import DocumentRecord  # noqa: E402
from src.rag.db.session import session_scope  # noqa: E402
from src.rag.services.transformation import TransformationService  # noqa: E402
from src.rag.services.vector_store import QdrantVectorStore  # noqa: E402

APPLY = "--apply" in sys.argv
T = TransformationService()


def rebuild_body(doc: DocumentRecord) -> str:
    """Normalized body from stored chunks; overlapping chunks overwrite their shared span."""
    body = ""
    for chunk in sorted(doc.chunks, key=lambda c: c.char_offset):
        body = body[: chunk.char_offset] + chunk.text
    return body


def dedup_hash(doc: DocumentRecord) -> tuple[str, str]:
    """(hash under TransformationService.content_hash, how it was derived)."""
    if not doc.tasks:
        return doc.raw_content_hash, "kept: visualizer row, already content-only"
    body = rebuild_body(doc)
    if T.compute_content_hash(body) != doc.raw_content_hash:
        return doc.raw_content_hash, "kept: chunks don't rebuild the stored body (check by hand)"
    # Worker rows hashed extractor output, which prefixes the title (email "T", ticket "[P] T", wiki "# T").
    # ponytail: content whose own first line is exactly that prefix is indistinguishable; printed for review.
    first, _, rest = body.partition("\n")
    title = doc.title or ""
    prefixes = {T.clean_markdown(title), T.clean_markdown(f"# {title}")}
    if title and rest and (first in prefixes or re.fullmatch(rf"\[[A-Z]+\] {re.escape(title)}", first)):
        return T.compute_content_hash(rest), f"re-keyed: dropped title line {first!r}"
    return doc.raw_content_hash, "kept: no title prefix"


with session_scope() as db:
    groups: dict[str, list[DocumentRecord]] = defaultdict(list)
    for doc in db.query(DocumentRecord).order_by(DocumentRecord.created_at).all():
        new_hash, why = dedup_hash(doc)
        print(f"{doc.source_type}:{doc.source_document_id:<28} {why}")
        groups[new_hash].append(doc)

    store = QdrantVectorStore()
    removed = 0
    for new_hash, (keep, *copies) in groups.items():
        if copies:
            print(f"\nkeep {keep.source_type}:{keep.source_document_id}  delete {[f'{d.source_type}:{d.source_document_id}' for d in copies]}")
        if not APPLY:
            continue
        for copy in copies:
            # Points are keyed by the Postgres id (API) or the source id (visualizer); never touch the keeper's keys.
            store.delete_documents(list({copy.id, copy.source_document_id} - {keep.id, keep.source_document_id}))
            db.delete(copy)  # ORM cascade removes its chunks and tasks
            removed += 1
        db.flush()
        keep.raw_content_hash = new_hash

    print(f"\n{len(groups)} unique documents, {sum(len(g) - 1 for g in groups.values())} copies"
          + (f", {removed} deleted" if APPLY else " (dry run, nothing changed; pass --apply)"))

if APPLY:
    with session_scope() as db:
        chunks = sum(d.chunk_count for d in db.query(DocumentRecord).all())
        print(f"postgres: {db.query(DocumentRecord).count()} documents, {chunks} chunks; "
              f"qdrant: {store.client.count(store.collection_name).count} points")
