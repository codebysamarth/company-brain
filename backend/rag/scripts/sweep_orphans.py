"""Make Qdrant follow Postgres now, e.g. right after deleting rows by hand in psql/pgAdmin.

The Celery worker runs the same sweep on every start. Idempotent; prints what it changed.

    .venv/Scripts/python.exe scripts/sweep_orphans.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.rag.db.session import session_scope  # noqa: E402
from src.rag.services.document_service import sweep_orphans  # noqa: E402
from src.rag.services.vector_store import QdrantVectorStore  # noqa: E402

with session_scope() as db:
    report = sweep_orphans(db, QdrantVectorStore())
for field, values in report.model_dump().items():
    print(f"{field:<16} {len(values):>3}  {', '.join(values)}")
