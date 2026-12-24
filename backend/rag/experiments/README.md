# Retrieval experiments

Offline, reproducible comparison of retrieval architectures. The plan, the pre-registered acceptance criteria, the results and the recommendation are in `docs/EXPERIMENTS.md`. Nothing here touches the live stack: every experiment builds its own Qdrant local-mode index under `_indexes/` (git-ignored) and reuses the production extractor, cleaner, chunker, embedder (including the query instruction) and reranker from `src/rag`.

```
dataset/      corpus_v1.py (30 labelled docs) + distractors_v1.json (415 frozen simulation records)
              questions_v1.py (144 questions), schema.py (gold-label schema), validate.py -> gold_v1.json
harness/      corpus (shared ingestion + sections), units (chunkings), index (Qdrant + BM25),
              pipeline (query path + context budget), metrics, run
a_chunk256/  b_chunk512/  c_parent_child/  d_hybrid_contextual/  e_long_context/
              run.py = the configs; results/<date>_<config>.json = raw per-question output
compare.py    newest result per config -> summary.md (tables, bootstrap vs B0, gate check)
```

Run from the repo root (each config takes ~4-8 min on CPU, mostly reranking):

```bash
.venv/Scripts/python.exe -m experiments.dataset.validate      # checks every gold quote, writes gold_v1.json
.venv/Scripts/python.exe -m experiments.b_chunk512.run        # B0 baseline + B
.venv/Scripts/python.exe -m experiments.a_chunk256.run
.venv/Scripts/python.exe -m experiments.c_parent_child.run
.venv/Scripts/python.exe -m experiments.d_hybrid_contextual.run   # D + 3 ablations
.venv/Scripts/python.exe -m experiments.e_long_context.run    # downloads Alibaba-NLP/gte-modernbert-base once
.venv/Scripts/python.exe -m experiments.compare
```

New experiment: add a folder with a `run.py` that lists `Config(...)` entries (see `harness/pipeline.py:Config`), then add its name to `ORDER` in `compare.py`. Do not edit `dataset/*_v1`: a changed corpus or label changes the dataset hash, and `compare.py` refuses to mix hashes. Make a `_v2` instead.

Not measured (no LLM in this project): answer correctness, groundedness, citation accuracy of generated answers, and LLM abstention. Each result file stores the exact context units per question (`ctx2000.units`), so a generation and judge stage can be added later without re-running retrieval.
