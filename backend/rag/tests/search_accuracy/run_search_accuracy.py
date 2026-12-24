"""Live search accuracy eval: ingest dataset.DOCUMENTS through the API, ask every question via POST /api/v1/search, score it.

Needs the running stack (API + Celery worker + Postgres/Redis/Qdrant), so it is deliberately not named test_*.py and pytest
never collects it. Re-runs are safe: each document's previous copy is deleted through the API before it is resubmitted.

Usage (from the repo root):
    .venv/Scripts/python.exe -m tests.search_accuracy.run_search_accuracy [base_url] [label]
Writes tests/search_accuracy/results/<date>_<label>.json and prints top-1 / top-3 / MRR.
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx

from tests.search_accuracy.dataset import DOCUMENTS, OUT_OF_CORPUS_QUESTIONS, QUESTIONS

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
LABEL = sys.argv[2] if len(sys.argv) > 2 else "run"
H = {"X-API-Key": "default-dev-key"}
RESULTS_DIR = Path(__file__).with_name("results")
c = httpx.Client(base_url=BASE, timeout=120)


def ingest() -> None:
    """Submit every document (deleting any previous copy first) and wait for the worker."""
    task_ids = {}
    for d in DOCUMENTS:
        c.delete(f"/api/v1/documents/{d['source_type']}/{d['source_document_id']}", headers=H)  # 404 on first run is fine
        r = c.post("/api/v1/documents", headers=H, json=d)
        assert r.status_code == 202, (d["source_document_id"], r.status_code, r.text)
        task_ids[d["source_document_id"]] = r.json()["task_id"]
    for sid, tid in task_ids.items():
        while (t := c.get(f"/api/v1/tasks/{tid}", headers=H).json())["status"] not in ("completed", "failed"):
            time.sleep(1)
        assert t["status"] == "completed", (sid, t)
        print(f"indexed {sid}", flush=True)


def source(r: dict) -> str:
    m = r["source_metadata"]
    return m["source_document_id"] if m["source_document_id"].startswith("eval-") else f"OTHER:{m['source_type']}/{m['source_document_id']}"


def search(q: str, filters: dict, top_k: int = 5) -> list[dict]:
    r = c.post("/api/v1/search", headers=H, json={"query": q, "top_k": top_k, "filters": filters})
    assert r.status_code == 200, r.text
    return r.json()["results"]


def summarize(questions: list[dict]) -> None:
    """Answer rank = first result from the expected document whose chunk holds every answer string."""
    n = len(questions)
    doc_ranks, answer_ranks = [], []
    for q in questions:
        doc_ranks.append(next((r["rank"] for r in q["results"] if r["source"] == q["expected"]), None))
        answer_ranks.append(next((r["rank"] for r in q["results"] if r["source"] == q["expected"] and r["has_answer"]), None))
        if answer_ranks[-1] != 1:
            print(f"  answer rank {answer_ranks[-1]}: {q['q']}")
    print(f"top-1 document {sum(r == 1 for r in doc_ranks)}/{n} | top-1 answer chunk {sum(r == 1 for r in answer_ranks)}/{n} | "
          f"answer in top 3 {sum(bool(r and r <= 3) for r in answer_ranks)}/{n} | MRR {sum(1 / r for r in answer_ranks if r) / n:.3f}")


def main() -> None:
    ingest()
    out = {"questions": [], "out_of_corpus": []}
    for q, expected, answers, filters in QUESTIONS:
        rows = [{
            "rank": i + 1,
            "source": source(r),
            "score": round(r["relevance_score"], 4),
            "chunk": f"{r['chunk_index'] + 1}/{r['total_chunks']}",
            "has_answer": all(a in r["chunk_text"] for a in answers),
            "text": r["chunk_text"],
        } for i, r in enumerate(search(q, filters))]
        out["questions"].append({"q": q, "expected": expected, "answers": answers, "filters": filters, "results": rows})
    for q in OUT_OF_CORPUS_QUESTIONS:
        out["out_of_corpus"].append({"q": q, "results": [{"source": source(r), "score": round(r["relevance_score"], 4)}
                                                         for r in search(q, {}, 3)]})
    path = RESULTS_DIR / f"{date.today().isoformat()}_{LABEL}.json"
    path.write_text(json.dumps(out, indent=1))
    summarize(out["questions"])
    print(f"out-of-corpus best scores: {[q['results'][0]['score'] for q in out['out_of_corpus']]}")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
