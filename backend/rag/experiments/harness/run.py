"""Run one or more experiment configs end to end and write one result JSON per config.

Per config: build units -> embed + upsert into a fresh index (timed: ingestion throughput) -> warm-up query -> every
question (timed: latency) -> metrics overall, per split and per category -> <experiment folder>/results/<date>_<name>.json.
"""
import json
import os
import platform
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

import torch

from experiments.dataset.questions_v1 import VERSION, questions
from experiments.dataset.validate import dataset_hash, splits
from experiments.harness.corpus import load_corpus
from experiments.harness.index import Index
from experiments.harness.metrics import aggregate, latency, score_question, tune_abstention
from experiments.harness.pipeline import BUDGETS, DEPTH, HYBRID_CANDIDATES, Config, Pipeline, tokens
from experiments.harness.units import chunker, flat_units, parent_child_units
from src.rag.config.settings import settings
from src.rag.services.embedding import EmbeddingService
from src.rag.services.retrieval import Reranker

INDEX_ROOT = Path(__file__).resolve().parents[1] / "_indexes"


def _units(config: Config, docs, hf_tokenizer):
    if config.chunking == "prod":
        return flat_units(docs, chunker(settings.CHUNK_SIZE, settings.CHUNK_OVERLAP))
    if config.chunking == "flat":
        return flat_units(docs, chunker(config.chunk_size, config.chunk_overlap, hf_tokenizer))
    child = chunker(config.chunk_size, config.chunk_overlap, hf_tokenizer)
    return parent_child_units(docs, child, chunker(config.parent_size, 0), config.header)


def run_one(config: Config, out_dir: Path) -> dict:
    docs = load_corpus()
    embedder, reranker = EmbeddingService(config.embed_model), Reranker()
    model = embedder.model
    reranker.model  # load before timing
    t0, c0 = time.perf_counter(), time.process_time()
    units = _units(config, docs, model.tokenizer)
    chunk_s = time.perf_counter() - t0
    vectors = embedder.embed_texts([u.text for u in units])
    embed_s = time.perf_counter() - t0 - chunk_s
    index = Index(INDEX_ROOT / config.name, units, vectors)
    ingest_s, ingest_cpu = time.perf_counter() - t0, time.process_time() - c0

    model_tokens = [len(ids) for ids in model.tokenizer([u.text for u in units], verbose=False)["input_ids"]]
    rerank_tokens = [len(ids) for ids in reranker.model.tokenizer([u.text for u in units], verbose=False)["input_ids"]]
    store = {
        "units": len(units), "parents": len({u.parent.uid for u in units if u.parent}) or None,
        "vector_dim": len(vectors[0]), "vector_bytes": len(vectors) * len(vectors[0]) * 4,
        "qdrant_disk_bytes": index.disk_bytes(),
        "unit_model_tokens_mean": round(sum(model_tokens) / len(units), 1), "unit_model_tokens_max": max(model_tokens),
        "embed_max_seq_length": model.max_seq_length,
        "units_truncated_by_embedder": sum(n > model.max_seq_length for n in model_tokens),
        "units_over_reranker_window": sum(n > 512 for n in rerank_tokens) if config.rerank else None,
        "corpus_cl100k_tokens": sum(tokens(d.norm.body_text) for d in docs),
    }
    ingest = {"seconds": round(ingest_s, 3), "chunk_seconds": round(chunk_s, 3), "embed_seconds": round(embed_s, 3),
              "cpu_seconds": round(ingest_cpu, 3), "docs_per_s": round(len(docs) / ingest_s, 2),
              "units_per_s": round(len(units) / ingest_s, 2), "model_tokens_per_s": round(sum(model_tokens) / ingest_s, 1)}

    pipe = Pipeline(config, index, embedder, reranker)
    pipe.retrieve("warm-up query", ("all",), {})
    qs, split = questions(), splits(questions())
    records = []
    for q in qs:
        rec = score_question(q, pipe.retrieve(q.text, q.groups, q.filters))
        rec["split"] = split[q.qid]
        records.append(rec)
    index.close()

    by_split = {s: aggregate([r for r in records if r["split"] == s]) for s in ("dev", "test")}
    cats = defaultdict(list)
    for r in records:
        cats[r["category"]].append(r)
    result = {
        "experiment": config.name, "date": date.today().isoformat(), "config": config.__dict__,
        "reranker": settings.RERANKER_MODEL if config.rerank else None, "depth": DEPTH,
        "hybrid_candidates": HYBRID_CANDIDATES if config.hybrid else None, "context_budgets": BUDGETS,
        "dataset": {"version": VERSION, "hash": dataset_hash(), "questions": len(qs), "documents": len(docs)},
        "environment": {"python": sys.version.split()[0], "torch": torch.__version__, "torch_threads": torch.get_num_threads(),
                        "cpu_count": os.cpu_count(), "platform": platform.platform()},
        "store": store, "ingest": ingest, "latency": latency(records),
        "overall": aggregate(records), "dev": by_split["dev"], "test": by_split["test"],
        "by_category": {c: aggregate(rs) for c, rs in sorted(cats.items())},
        "abstention": tune_abstention([r for r in records if r["split"] == "dev"], [r for r in records if r["split"] == "test"]),
        "questions": records,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{result['date']}_{config.name}.json"
    path.write_text(json.dumps(result, indent=1))
    o = result["overall"]
    print(f"{config.name}: units {len(units)} | R@5 {o['recall@5']} R@10 {o['recall@10']} R@20 {o['recall@20']} | MRR {o['mrr']} "
          f"| ctx2000 complete {o['ctx2000_complete']} | stale-first {o['stale_first']} | leaks {o['leaks']} "
          f"| p50 {result['latency']['p50_s']}s p95 {result['latency']['p95_s']}s | wrote {path.name}", flush=True)
    return result


def run_all(configs: list[Config], experiment_dir: Path) -> None:
    for config in configs:
        run_one(config, experiment_dir / "results")
