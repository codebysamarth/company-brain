"""Re-embed every indexed document with settings.EMBEDDING_MODEL into settings.QDRANT_COLLECTION_NAME (BUG-008).

Reads chunk ids, text and metadata from the old model's collection and never writes to it, so that collection stays as the
rollback. Stop the API and Celery worker first. Idempotent: re-run it after fixing any failures it reports.

    .venv/Scripts/python.exe scripts/reembed_collection.py [source_collection]   # default: corporate_knowledge
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.rag.config.settings import settings  # noqa: E402
from src.rag.db.session import session_scope  # noqa: E402
from src.rag.services.indexing import reembed_all  # noqa: E402
from src.rag.services.vector_store import QdrantVectorStore  # noqa: E402

source_name = sys.argv[1] if len(sys.argv) > 1 else "corporate_knowledge"
if source_name == settings.QDRANT_COLLECTION_NAME:
    sys.exit(f"source and target are both {source_name}: the old and new model's vectors would mix")

print(f"{source_name} -> {settings.QDRANT_COLLECTION_NAME} with {settings.EMBEDDING_MODEL}")
with session_scope() as db:
    report = reembed_all(db, QdrantVectorStore(collection_name=source_name), QdrantVectorStore())

print(f"reembedded {len(report.reembedded)}  failed {len(report.failed)}  skipped {len(report.skipped)}")
for doc_id, error in report.failed.items():
    print(f"  FAILED  {doc_id}: {error}")
for doc_id, status in report.skipped.items():
    print(f"  skipped {doc_id}: status {status}")
print(f"points: target {report.target_points}, expected {report.expected_points}, "
      f"not from {settings.EMBEDDING_MODEL}: {report.foreign_model_points}")
ok = not report.failed and report.target_points == report.expected_points and report.foreign_model_points == 0
print("OK" if ok else "NOT OK: fix the above and re-run")
sys.exit(0 if ok else 1)
