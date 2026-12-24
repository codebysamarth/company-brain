"""Replay: the deployed search path (experiment D as built in src/rag) over the frozen v1 dataset.

Not a new architecture, a parity check: every document goes through `indexing.preview_document` (production normalize,
sections, parent/child chunking, header, embedding) into a Qdrant local-mode collection built by `QdrantVectorStore`
(dense + native BM25 sparse vectors), and every question through `retrieval.search` (hybrid RRF, rerank, parent dedupe).
Scored with the harness metrics, so the numbers sit next to D_full in docs/EXPERIMENTS.md.

Differences from the harness, by design of the deployed API: there is no ACL filter in production, so hits the asking
user cannot see are dropped after retrieval (leaks are 0 by construction); `top_k` is DEPTH parents, not DEPTH children.
The output goes to replay_<date>.json, outside results/, so compare.py does not mix it with Config runs.

    .venv/Scripts/python.exe -m experiments.p_production.run
"""
import json
import shutil
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from unittest.mock import patch

from qdrant_client import QdrantClient

from experiments.dataset.corpus_v1 import documents
from experiments.dataset.questions_v1 import VERSION, questions
from experiments.dataset.validate import dataset_hash, splits
from experiments.harness.corpus import load_corpus
from experiments.harness.metrics import aggregate, latency, score_question, tune_abstention
from experiments.harness.pipeline import DEPTH, Retrieval
from experiments.harness.units import Unit
from src.rag.services import retrieval
from src.rag.services.extraction import SourceExtractor
from src.rag.services.indexing import preview_document
from src.rag.services.vector_store import QdrantVectorStore

INDEX = Path(__file__).resolve().parents[1] / "_indexes" / "P_production"


def build_store() -> tuple[QdrantVectorStore, int, float]:
    shutil.rmtree(INDEX, ignore_errors=True)
    store = QdrantVectorStore(client=QdrantClient(path=str(INDEX)), collection_name="replay")
    store.init_collection()
    t0, points = time.perf_counter(), 0
    for payload in documents():
        text, meta = SourceExtractor.extract(payload["source_type"], payload)
        indexed = preview_document(payload["source_document_id"], text, meta)
        store.upsert_document_embeddings(payload["source_document_id"], indexed.embeddings)
        points += len(indexed.embeddings)
    return store, points, time.perf_counter() - t0


def main() -> None:
    docs = {d.doc_id: d for d in load_corpus()}
    store, points, ingest_s = build_store()
    qs, split = questions(), splits(questions())
    records = []
    with patch.object(retrieval, "QdrantVectorStore", return_value=store):
        retrieval.search("warm-up query", 1, {})
        for q in qs:
            wall, cpu = time.perf_counter(), time.process_time()
            results = retrieval.search(q.text, DEPTH, q.filters)
            seconds, cpu_seconds = time.perf_counter() - wall, time.process_time() - cpu
            units = [Unit(f"{r.document_id}#{r.chunk_index}", docs[r.document_id], r.chunk_text, r.chunk_text)
                     for r in results if set(docs[r.document_id].acl) & set(q.groups)]
            top = results[0].relevance_score if results else 0.0
            rec = score_question(q, Retrieval(units, top, seconds, cpu_seconds))
            rec["split"] = split[q.qid]
            records.append(rec)

    cats = defaultdict(list)
    for r in records:
        cats[r["category"]].append(r)
    result = {
        "experiment": "P_production_replay", "date": date.today().isoformat(),
        "dataset": {"version": VERSION, "hash": dataset_hash(), "questions": len(qs), "documents": len(docs)},
        "store": {"points": points, "ingest_seconds": round(ingest_s, 1)}, "latency": latency(records),
        "overall": aggregate(records), "dev": aggregate([r for r in records if r["split"] == "dev"]),
        "test": aggregate([r for r in records if r["split"] == "test"]),
        "by_category": {c: aggregate(rs) for c, rs in sorted(cats.items())},
        "abstention": tune_abstention([r for r in records if r["split"] == "dev"], [r for r in records if r["split"] == "test"]),
        "questions": records,
    }
    path = Path(__file__).parent / f"replay_{result['date']}.json"
    path.write_text(json.dumps(result, indent=1))
    o = result["overall"]
    print(f"P_production_replay: points {points} | R@5 {o['recall@5']} R@10 {o['recall@10']} R@20 {o['recall@20']} | "
          f"MRR {o['mrr']} | ctx2000 complete {o['ctx2000_complete']} | stale-first {o['stale_first']} | "
          f"p50 {result['latency']['p50_s']}s p95 {result['latency']['p95_s']}s | wrote {path.name}", flush=True)


if __name__ == "__main__":
    main()
