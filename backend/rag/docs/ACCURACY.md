# Search accuracy ledger

One row per eval run. Same harness every time: `tests/search_accuracy/` (10 docs, 38 paraphrased questions; the live corpus also holds 12 smoke/sample docs that act as distractors). Raw results: `tests/search_accuracy/results/<date>_<label>.json`.

**Primary metric:** top-1 answer chunk, meaning the first result comes from the expected document and contains every answer string. With 38 questions, ±1 is 2.6 points, which is noise-sized.

| Date | Label | Change vs previous | Top-1 answer | Top-3 | Top-5 | MRR | Verdict |
|---|---|---|---|---|---|---|---|
| 2026-10-18 | `chunk512_baseline` | MiniLM, 512/50 chunks | **32/38** (84.2%) | 37 | 38 | 0.901 | baseline |
| 2026-10-18 | `chunk240_experiment` | MiniLM, 240/40 chunks (env only, reverted) | 31/38 | 37 | 38 | 0.893 | fixed 3, broke 4: no gain |
| 2026-10-18 | `bge_small_chunk512` | `BAAI/bge-small-en-v1.5`, 512/50 (BUG-008, deployed) | 31/38 (81.6%) | 35 | 37 | 0.880 | no gain |
| 2026-10-18 | offline, not deployed | bge + query instruction `"Represent this sentence for searching relevant passages: "` | **33/38** (86.8%) | 37 | n/a | n/a | best so far; not live yet |
| 2026-10-19 | offline (`rerank_check.py`) | plan #1 only: query instruction, reproduced | 33/38 | 37 | 38 | 0.914 | +2; every answer now in dense top 4 |
| 2026-10-19 | offline | #1 + `BAAI/bge-reranker-base`, 20 candidates | 37/38 | 38 | 38 | 0.987 | same as MiniLM reranker at ~7x the CPU time (13 s/query, contended): rejected |
| 2026-10-19 | offline | #1 + `cross-encoder/ms-marco-MiniLM-L-6-v2`, 20 / 10 / 5 candidates | 37/38 each | 38 | 38 | 0.987 | 2.8 / 1.4 / 0.5 s per query; accuracy flat, cost linear in candidates |
| 2026-10-19 | `bge_prefix_rerank_minilm10` | **#1 + #2 deployed**: query instruction + MiniLM cross-encoder over 10 candidates | **37/38** (97.4%) | **38** | 38 | **0.987** | **+6 vs live bge, +5 vs old baseline.** Only miss: #7 (receipt for a 15 dollar taxi), rank 2. Search p50 1.66 s (was ~50 ms) |
| 2026-10-22 | `hybrid_parent_child_D` | **Experiment D deployed** (FEAT-009): sections -> 512 parents -> 128/16 bge-token children with header, dense + BM25 RRF, rerank 10 children, parent results | 37/38 (97.4%) | 37 | 37 | 0.980 | top-1 **document** 38/38. Same single miss (#7 taxi receipt, needs 15 < 25): rank 2 -> 4. Search p50 ~0.35 s (was 1.66 s). Offline 144-question replay: MRR 0.9405, ctx2000 99.2 (D_full 0.9407 / 100) |
| 2026-10-27 | `overlap_fix_ocr` | BUG-016 (chunk windows no longer repeat a sentence at boundaries) + OCR image chunks (FEAT-010) | 37/38 (97.4%) | 37 | 37 | 0.980 | unchanged; top-1 document 38/38; same miss (#7 taxi receipt, rank 4). Offline 144-question replay not rerun |

The offline harness (`prefix_check.py`, kept in a session scratchpad, not in the repo) queries the same live collection with the same filters. Its no-prefix arm reproduced the live 31/38 exactly.

**2026-10-19 experiment suite (EXP-001):** 144-question offline bank over 445 docs; five architectures + ablations. See `docs/EXPERIMENTS.md`. Headline: parent/child + header + hybrid BM25 (D_full) reaches 100% evidence-in-context vs 85.3% for the deployed path, but fails the pre-registered stale-first gate, so nothing deployed changed.

## bge vs MiniLM: what changed per question
- Fixed: #11 (customer-data leak: 3 -> 1).
- Improved, still a miss: #29 (TLS expiry: 3 -> 2).
- Regressed: #12 (meeting hours: 1 -> 2), #25 (desk booking: 1 -> 2).
- Worse: #8 (status page: 2 -> out of the top 5), #10 (rollback: 4 -> 5), #15 (laptop return: 3 -> 4).

## Why bge did not improve accuracy (evidence from the result JSONs)
1. **Truncation was not the bottleneck.** Every bge miss has its answer inside the 510-token window (checked by token position).
2. **bge scores sit close together, so near-ties flip.**
   - Top-1 scores range 0.64-0.84 (MiniLM: 0.31-0.77), and the median top-1/top-2 gap halved from 0.165 to 0.078.
   - #8 lost by 0.0014, #25 by 0.013, #12 by 0.037.
   - Generic smoke docs win the ties: `1792340260-onboarding` takes #12 and #25, and `1792340260-deploy` takes #10 and #30.
3. **No query instruction.** bge is trained with it on the query side. Without it, a question is embedded like a passage; with it, accuracy is +2 offline.
4. **Whole-chunk dilution.** With the full 512 tokens embedded, a multi-topic section becomes one averaged vector. #8 loses to chunk 2/2 of the same runbook. MiniLM's 256-token cut had kept vectors narrower by accident.
5. **Side effect: score thresholds are invalid.** Out-of-corpus best scores are now 0.60-0.63 (MiniLM: at most 0.26), close to real hits, so any relevance cutoff must be re-tuned.

## 2026-10-19 result of #1 and #2
- Live 31 -> **37/38** top-1, 35 -> 38/38 top-3. Nothing removed from the index (22 docs, 31 chunks == 31 points, 0 orphans): reranking only reorders what dense search already found, so no material is lost.
- **Do not add a score cutoff yet.** Out-of-corpus best scores are now 0.0002 / 0.0 / 0.0 (bge cosine: 0.60-0.63), but correct top-1 hits range 0.0005-0.9998 (median 0.72). The laptop-return answer scores 0.0005 and the parking one 0.0058, so any cutoff above ~0.0003 would drop real answers. Ranking is reliable; the absolute score is not a calibrated relevance probability.
- **Cost:** reranking is ~0.14 s per candidate on this CPU, so search went from ~50 ms to p50 1.66 s (10 candidates). `RERANK_CANDIDATES` trades latency against headroom: on this eval every answer is in dense top 4, so 5 would score the same at ~0.5 s; 20 (the original plan) costs ~2.8 s.
- **Known limit:** the cross-encoder reads at most 512 WordPieces of query + chunk, so the last ~10-80 tokens of the longest chunks are not seen by the reranker (dense search still ranked them). No eval answer sits there. Plan #5 (size chunks with the embedding tokenizer) removes this too.
- The eval corpus is small (31 points). On a bigger corpus, check that the answer still lands within `RERANK_CANDIDATES` (log "answer within top N candidates", as `rerank_check.py` does) before lowering it.

## Improvement plan (agreed 2026-10-18): #1 and #2 **done 2026-10-19**
One change at a time. Rerun the eval after each and add a row to the ledger above. Today's bar: 31/38 live (bge), 32/38 old baseline, 33/38 offline with #1.

| # | Change | Evidence | Effort | Status |
|---|---|---|---|---|
| 1 | **BGE query instruction**: prefix only the search query with `"Represent this sentence for searching relevant passages: "`; documents stay as they are, so no re-index is needed | Measured offline on the live collection: **33/38** top-1, 37/38 top-3 (vs 31 and 35 without it) | ~2 lines in `api/search.py` and the visualizer search (`api/visualizer.py`); one test | **done 2026-10-19** (`EmbeddingService.embed_query`): 33/38 |
| 2 | **Cross-encoder reranker**: fetch the top 20 from Qdrant, re-score each (query, chunk) pair with e.g. `BAAI/bge-reranker-base`, return the top_k | The answer is already in the top 5 for 37/38 questions, so ranking is the problem. Misses are near-ties (#8 lost by 0.0014, #25 by 0.013, #12 by 0.037), which a reranker is built to settle. Not measured yet | New model (no new library: sentence-transformers `CrossEncoder`); ~0.1-0.3 s per search on CPU; check the mock and cache pattern in `EmbeddingService` | **done 2026-10-19** (`services/retrieval.py`, ms-marco-MiniLM-L-6-v2, 10 candidates): 37/38 live |
| 3 | **Heading/section-aware chunking**: split at section headings and prefix each chunk with its title and heading | #8 loses to chunk 2/2 of the same runbook (a multi-topic chunk averaged into one vector). The 240-token test showed blind size cuts hurt because they split sections from their headings | Change to `TokenChunker` plus a re-index | **measured offline (EXP-001, C/D)**: parent/child sections lift evidence-in-context 85.3 -> 95.3 (C); adding the title/heading header +3.9 more. Not deployed: fails the stale-first gate, see docs/EXPERIMENTS.md §8 |
| 4 | **Hybrid search**: sparse/BM25 combined with dense | Exact terms such as "Robin app", "ingress controller" and IDs like `INC-9481` embed poorly (noted in an earlier eval) | Qdrant sparse vectors; medium | **measured offline (EXP-001, D ablation)**: the largest single contributor (-6.2 evidence-in-context and -7.2 R@10 without it; exact-id questions 91 -> 100). Not deployed (same gate) |
| 5 | **Size chunks with the embedding tokenizer**, so none exceeds 510 WordPieces | Removes the residual 6-72 token truncation. No current miss depends on it | Small (tokenizer swap in the size check) | **measured offline (EXP-001, B vs B0)**: deployed sizing truncates 13/540 chunks on the 445-doc corpus (longest 607); bge-tokenizer sizing removes all of them at no measurable accuracy cost (84.5 vs 85.3, CI spans 0). Ready to implement |
| 6 | **Grow the eval** past 38 questions | ±1 question = 2.6 points, so small changes are noise | Writing questions | **done 2026-10-19** as an offline bank: 144 questions, 11 categories, 445 docs (`experiments/dataset/`, gold `gold_v1.json`). The live 38-question harness is unchanged |

Relevance thresholds: re-tune on the reranker scale (see the 2026-10-19 result above). Plan #6 is done as the offline EXP-001 bank (144 questions). Next, in order: #5 (tokenizer-sized chunks, measured safe), then experiment F (freshness, docs/EXPERIMENTS.md §8) before deploying #3 + #4.

## Considered, not chosen
- **HyDE** (embed an LLM-written fake answer instead of the question): same goal as #1 but needs an LLM call per search, and the pipeline has no LLM. Revisit only if #1 and #2 fall short.
- **JEPA**: a self-supervised training architecture, not a retrieval technique.
- **jina-embeddings-v3** (8192 tokens, 1024 dims): context length is no longer the bottleneck, and 1024 dims means a new collection and a full re-embed.
