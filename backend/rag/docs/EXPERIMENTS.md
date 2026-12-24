# Retrieval experiments

Experiment log for the enterprise RAG retrieval evaluation (EXP-001, 2026-10-19). Code, data and raw results are in `experiments/` (see `experiments/README.md`). Generated tables: `experiments/summary.md` (`python -m experiments.compare`).

**Labels used below:**
- **Measured**: a number read from a result file in `experiments/*/results/`.
- **Hypothesis**: what an experiment was designed to test, stated before running.
- **Recommendation**: a judgement made from the measured numbers.

Nothing here is a published benchmark. All numbers come from this corpus on this machine (16-core Windows CPU, no GPU).

## Acceptance criteria (pre-registered 2026-10-19, written before any experiment ran)

Primary metric: **context completeness @2000**. This is the share of answerable questions where every gold evidence item is inside the context handed to the LLM: 2000 cl100k tokens, filled greedily in rank order, the same for every experiment. Recall@k alone is not comparable across chunkings, because a bigger unit contains more quotes at the same k.

A configuration replaces the baseline (B0, the deployed path) only if **all** of these hold:
1. **Better primary metric on dev**: at least +5 points, and the paired-bootstrap 95% interval of the difference excludes 0.
2. **Generalises**: on the held-out test split the difference is ≥ 0.
3. **No permission leaks**: 0 units from documents the user cannot see, in any ranked list (hard gate).
4. **No staleness regression**: the stale-first rate is not worse than B0.
5. **Recall@10 is not worse** than B0 by more than 2 points.
6. **Latency**: p95 ≤ 3.0 s per query on this CPU (B0 runs ~1.7 s live).
7. **Storage**: index size ≤ 3× B0.

On a tie, choose the configuration with fewer components (no BM25 beats BM25, one model beats two).
Abstention is reported but not gated: it is retrieval-level only (a threshold on the top score, tuned on dev), because no LLM is available.

## 1. Evaluation architecture and workflow

```
dataset v1 (frozen, hashed)                     per experiment config (separate index each)
  30 labelled docs + 415 simulation distractors   units:  prod | flat (model tokenizer) | parent/child (+ header)
  144 questions, gold quotes -> validate.py  -->  embed (EmbeddingService) -> Qdrant local index (+ BM25)
                                                  query:  embed_query -> dense top 20/30 [+ BM25 30 -> RRF]
shared ingestion (production code)                        -> rerank head 10 (production Reranker) -> top 20
  SourceExtractor -> indexing._normalize                  -> [child -> parent dedup]
  + structure-aware sections (headings,           context: greedy fill, 2000 / 1000 cl100k, "[n] title (source, date)"
    email-thread message headers)                 score:  recall/MRR/nDCG on ranks, completeness on context,
                                                          stale, leaks, latency, CPU, index size, ingest rate
                                                  compare.py: bootstrap vs B0 on dev, confirm on test, gates
```

- **Shared:** corpus snapshot, questions, context budget and context layout, metrics, and the production extractor, cleaner, chunker, `EmbeddingService` (incl. query instruction) and `Reranker`.
- **Varied per experiment:** chunking, embedding model, hybrid, contextual header, reranking.
- **Not built:** answer generation and LLM judging. There is no LLM in the project and no API key on this machine. Each result file stores the exact context units per question (`ctx2000.units`), so a generation stage can be added without re-running retrieval.

### Baseline verification (measured)
- **Query instruction:** `"Represent this sentence for searching relevant passages: "` matches the BAAI/bge-small-en-v1.5 model card (README, model table row for bge-small-en-v1.5). It is applied only to queries (`EmbeddingService.embed_query`). gte-modernbert-base (E) declares no prompts in `config_sentence_transformers.json`, so E correctly gets none.
- **Truncation, a real production defect:**
  - B0 (the worker as deployed: tiktoken cl100k 512/50) produced **13 of 540 chunks longer than bge's 512-token window** (longest 607 WordPieces). Their tails are not embedded.
  - B (same size, chunked with the bge tokenizer at 510 + 2 special tokens) has 0.
  - The MiniLM cross-encoder also reads at most 512 tokens: 14 of E's 537 long chunks exceed it in E_gte1024_rerank.

## 2. The five experiments

| Exp | Config(s) | Retrieval unit | Context to LLM | Hypothesis | Advantages | Limitations | Decides success |
|---|---|---|---|---|---|---|---|
| B0 | `B0_baseline_prod` | worker as deployed: 512/50 cl100k chunks, dense bge + query instruction, MiniLM rerank over 10 | retrieved chunks | baseline | live today | truncates 13 chunks | n/a |
| A | `A_chunk256` | 256/25 bge-token chunks, same retrieval | retrieved chunks | narrower vectors match narrow questions better (less averaging) | cheap, half the rerank cost | facts split from their headings | ctx completeness, R@10 |
| B | `B_chunk510` | 510/50 bge-token chunks, same retrieval | retrieved chunks | enforcing the model tokenizer removes truncation without losing accuracy | no truncation | multi-topic chunks dilute | no regression vs B0 |
| C | `C_child128_parent` | 128/16 child chunks inside structure sections (parents ≤ 512 cl100k), dense + rerank | parent sections, deduplicated | precise small matches plus full section context beat either alone | precise match, complete context | more units (1020), more storage | ctx completeness |
| D | `D_full` + 3 ablations | C plus a contextual header (`title > heading \| source \| date`), dense + BM25 via RRF (k=60, 30 each), rerank 10 | parent sections | header and keyword search fix ids, exact terms and look-alike documents | best coverage | extra component (BM25), stale ranking | ctx completeness; ablations attribute it |
| E | `E_gte1024`, `E_gte1024_rerank` | 1024/100 chunks, `Alibaba-NLP/gte-modernbert-base` (8192 tokens, 768-dim) | retrieved long chunks | one long-context vector per document beats chunking | no truncation, simple | **here every doc fits in one chunk** (longest 873 tokens), so this is whole-document retrieval; very slow ingestion on CPU | ctx completeness, ingest cost |

Every config uses the same corpus, questions, context budget, layout and metrics, and gets its own index directory. Recorded per config: chunk size and overlap, candidates, embedder, reranker, latency, CPU, index size, ingest rate (result JSON `config`, `store`, `ingest`, `latency`).

## 3. Question bank (v1, `experiments/dataset/questions_v1.py`)

144 questions over 445 documents (30 labelled + 415 distractors), 888 structure passages. The split is deterministic: every third question per category goes to the held-out test set. Dev: 87 answerable + 10 must-abstain. Test: 42 + 5. The 38 old eval questions (L01-L38) and 3 out-of-corpus questions are included and relabelled.

| Category | Dev/test | Representative question | What makes it hard |
|---|---|---|---|
| factual | 30/15 | "What test coverage is required for new code?" (handbook, 13 sections) | answer is one sentence in a long, multi-topic doc |
| context | 8/4 | "Who covers for the owner of the warehouse migration while the owner is away?" | the answer sentence says "my backup"; the owner is named elsewhere |
| thread | 6/3 | "Which logging vendor did we finally choose?" | the first message recommends a different vendor |
| cross_doc | 4/2 | "Who is the primary on-call in the week the Kubernetes upgrade was moved to?" | week 43 is in a Slack handoff, the name is in a rotation table |
| exact | 16/7 | "What caused INC-9481?" | a sibling ticket INC-9418 exists |
| table | 7/3 | "How many API requests per minute does the Business plan allow?" | the row and the header row must both be in the unit |
| conflict | 8/4 | "When does the 2026 winter break start?" | a correction email overrides the original |
| ambiguous | 2/1 | "What is the hotel limit?" | three caps (domestic, international, 4 cities): all needed |
| distractor | 4/2 | "What is the RTO for the payments database?" | a near-identical search-DB runbook |
| permission | 4/2 | "What is the salary range for a Staff Engineer?" asked by `all` vs `all,hr` | must abstain for one user, answer for the other |
| unanswerable | 8/4 | "What is the recovery time objective for the billing database?" | near-miss documents exist |

Corpus features added for this plan: markdown tables (pricing, support SLA, on-call rotation, rate limits, salary bands); a 13-section handbook; an outdated 2025 copy of the expense policy with the same title; a holiday email plus its correction; two threads whose decision changes (vendor, release date); three near-identical Harbor release notes; tickets INC-9481 / INC-9418; payments vs search failover runbooks; HR-only and security-only documents (`metadata.acl`).

## 4. Gold-label schema (`experiments/dataset/schema.py`, frozen as `gold_v1.json`)

| Field | Meaning |
|---|---|
| `qid`, `question`, `category`, `difficulty`, `split` | identity; difficulty defaults per category; split dev/test |
| `answerable`, `expected_answer` | false = must abstain (not in the corpus, or not visible to the user) |
| `evidence[]` = `{doc, passage, quotes[]}` | one item per fact needed; a unit supports it when it is from `doc` and contains **all** `quotes` verbatim. `passage` is the section id the quotes sit in (filled and checked by `validate.py`) |
| `stale_evidence[]` | an outdated or superseded statement that must not beat `evidence` |
| `user_groups`, `filters` | asking user's access groups (documents carry `metadata.acl`); search filters |

Labels are quotes, not chunk ids, so one gold set scores every chunking. `validate.py` asserts that every quote occurs in its document and inside one section, and that every evidence document is visible to the asker. All 144 passed. `dataset_hash` (d477ddb3e2df) is stored in every result, and `compare.py` refuses to mix hashes.

## 5. Metrics

| Metric | Definition | How measured |
|---|---|---|
| Recall@5/10/20 | share of evidence items supported by a unit in the top k | ranked list after rerank and parent dedup (what the context is built from); answerable questions |
| full_recall@k | all evidence items of a question in the top k | same |
| MRR | 1 / rank of the first supporting unit | same |
| nDCG@10 | gain 1 per evidence item at its first rank, normalised by the ideal; capped at 1 | same |
| **ctx2000 complete** (primary) / ctx1000 | every evidence item inside the context at that budget | greedy fill in rank order; a unit that doesn't fit is skipped, never cut |
| stale-first | stale unit ranked above the current one (or only the stale one found) | **denominator: the 13 questions with labelled stale evidence**, not all 144 |
| stale in context | a stale statement is inside the 2000-token context | same 13 |
| leaks | units from a document the asker cannot see, anywhere in the top 20 | all 144 questions |
| abstention | abstain when top score < τ; τ maximises balanced accuracy on dev, applied to test | retrieval-level only |
| failure attribution | "not retrieved in top 20" vs "retrieved but cut by budget" | generation failures: not measurable without an LLM |
| p50/p95 latency, CPU s/query | wall and process CPU time of embed + search + BM25 + rerank + dedup | sequential, warm models, after one warm-up query |
| index size, ingest rate | Qdrant local-store bytes; docs, units and model tokens per second for chunk + embed + upsert | per config |
| cost per query | CPU s/query × your vCPU-second price + ctx tokens × your LLM input price | no prices assumed here; the inputs are measured |

**Not measured** (needs an answering LLM): answer correctness, groundedness, citation accuracy and LLM abstention.

## 6. Execution checklist and tracking template

- [x] Corpus and questions frozen, validated, hashed (`validate.py`: 445 docs, 888 passages, 144 questions)
- [x] Acceptance criteria written before any run (above)
- [x] Separate index per config (`experiments/_indexes/<config>`)
- [x] Model tokenizer enforced (0 truncated units outside B0); reranker window overflow recorded
- [x] Same context budget and layout for all configs
- [x] Dev for decisions, test for confirmation; paired bootstrap per split
- [x] Every config run on the same dataset hash (compare.py asserts it)
- [ ] Answer generation + judge (blocked: no LLM)
- [ ] Larger corpus with long documents (> 2k tokens) before re-judging E

Tracking row (one per config; the result JSON has all fields): `date | config | dataset hash | chunking size/overlap | embedder | reranker/candidates | hybrid | header | units | truncated | R@5/10/20 | MRR | nDCG@10 | ctx2000/1000 | stale-first (n) | leaks | p50/p95 | CPU s/q | index MB | ingest docs/s | verdict`.

## 7. Results (measured, 2026-10-19, dataset v1 hash d477ddb3e2df)

### 7.0 First pass discarded: 30 documents is too easy
The first B0/B run used only the 30 labelled documents (33 chunks): R@20 = 100%, ctx2000 complete 99.2% (B0) and 98.5% (B), so nothing could be told apart. The 415 simulation records were then frozen as distractors (`distractors_v1.json`) and every config re-ran on the 445-document corpus. Only that run is reported below.

### 7.1 Overall

| Config | Units | Trunc. | R@5 | R@10 | R@20 | MRR | nDCG@10 | **ctx2000** | ctx1000 | stale-first (of 13) | Leaks | p50 s | p95 s | CPU s/q | Index MB | Ingest s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B0 baseline | 540 | **13** | 84.3 | 84.3 | 87.1 | 0.826 | 0.827 | 85.3 | 83.0 | 3 | 0 | 0.80 | 1.19 | 8.28 | 2.25 | 86 |
| A 256 | 707 | 0 | 85.7 | 85.7 | 87.1 | 0.822 | 0.830 | 86.1 | 85.3 | 2 | 0 | 0.42 | 0.52 | 4.88 | 2.94 | 44 |
| B 510 | 551 | 0 | 84.3 | 84.3 | 87.1 | 0.822 | 0.824 | 84.5 | 83.0 | 3 | 0 | 0.77 | 1.15 | 8.06 | 2.29 | 51 |
| C child/parent | 1020 | 0 | 92.1 | 92.1 | 95.7 | 0.891 | 0.894 | 95.3 | 93.8 | 7 | 0 | 0.46 | 0.80 | 3.01 | 4.23 | 66 |
| **D full** | 1020 | 0 | **97.9** | **98.6** | **100** | **0.941** | **0.953** | **100** | **97.7** | 7 | 0 | 0.38 | 0.45 | 2.46 | 4.23 | 90 |
| D − metadata | 1020 | 0 | 95.7 | 96.4 | 97.1 | 0.902 | 0.916 | 96.1 | 95.3 | 8 | 0 | 0.24 | 0.34 | 2.47 | 4.23 | 65 |
| D − keyword | 1020 | 0 | 91.4 | 91.4 | 94.3 | 0.878 | 0.885 | 93.8 | 92.2 | 8 | 0 | 0.21 | 0.28 | 2.51 | 4.23 | 55 |
| D − rerank | 1020 | 0 | 96.4 | 98.6 | 100 | 0.873 | 0.902 | 100 | 96.9 | 7 | 0 | **0.037** | **0.049** | **0.45** | 4.23 | 77 |
| E gte 1024 | 537 | 0 | 85.7 | 87.9 | 92.9 | 0.790 | 0.808 | 87.6 | 83.0 | 7 | 0 | 0.15 | 0.23 | 1.82 | 4.43 | **1366** |
| E gte 1024 + rerank | 537 | 0 | 87.9 | 87.9 | 92.9 | 0.839 | 0.846 | 87.6 | 84.5 | 5 | 0 | 0.76 | 1.07 | 8.78 | 4.43 | 1340 |

Context tokens used: 1792-1962 of 2000 for every config. Recall/MRR/context are over 129 answerable questions. Ingest = chunk + embed + upsert for all 445 docs.

### 7.2 Primary metric on dev vs held-out test, and gates

| Config | dev ctx2000 | test ctx2000 | dev diff vs B0 [95% CI] | test diff vs B0 [95% CI] | Gates |
|---|---|---|---|---|---|
| A 256 | 83.9 | 90.5 | +1.1 [−2.3, +5.7] | +0.0 [−7.1, +7.1] | fail: no dev gain |
| B 510 | 81.6 | 90.5 | −1.1 [−3.4, 0.0] | 0.0 | fail: no dev gain |
| C child/parent | 94.2 | 97.6 | +11.5 [+4.6, +19.5] | +7.1 [0.0, +16.7] | fail: stale-first |
| **D full** | 100 | 100 | **+17.2 [+9.2, +25.3]** | **+9.5 [+2.4, +19.0]** | **fail: stale-first only** |
| D − metadata | 94.2 | 100 | +11.5 [+4.6, +19.5] | +9.5 [+2.4, +19.0] | fail: stale-first |
| D − keyword | 94.2 | 92.9 | +11.5 [+5.7, +18.4] | +2.4 [−4.8, +11.9] | fail: stale-first |
| D − rerank | 100 | 100 | +17.2 [+9.2, +25.3] | +9.5 [+2.4, +19.0] | fail: stale-first |
| E gte | 87.4 | 88.1 | +4.6 [−2.3, +11.5] | −2.4 [−11.9, +7.1] | fail: dev gain, test, stale-first |
| E gte + rerank | 87.4 | 88.1 | +4.6 [−2.3, +11.5] | −2.4 [−11.9, +7.1] | fail: dev gain, test, stale-first |

B0: dev 82.8, test 90.5. All configs pass leaks (0), R@10, p95 ≤ 3 s and index ≤ 3× B0.

**Outcome under the pre-registered rule: no configuration replaces B0 in this round.** D_full clears every gate except gate 4 (stale-first 7/13 vs B0 3/13). The criteria are not being changed after the fact; section 8 explains what the stale-first gap is and proposes experiment F.

### 7.3 By category: ctx2000 complete (Recall@10 in `experiments/summary.md`)

| Config | context | cross_doc | distractor | exact | factual | thread | table / conflict / ambiguous / permission |
|---|---|---|---|---|---|---|---|
| B0 | 75.0 | 83.3 | 83.3 | 78.3 | 80.0 | 100 | 100 everywhere |
| A | 83.3 | 83.3 | 83.3 | 82.6 | 80.0 | 88.9 | 100 |
| C | 100 | 66.7 | 83.3 | 91.3 | 97.8 | 100 | 100 |
| D full | 100 | 100 | 100 | 100 | 100 | 100 | 100 |
| D − keyword | 100 | 66.7 | 83.3 | 91.3 | 93.3 | 100 | 100 |
| E gte | 83.3 | 83.3 | 100 | 87.0 | 80.0 | 100 | conflict 91.7, rest 100 |

Category n is small (cross_doc 6, distractor 6, context 12): one question in cross_doc is 16.7 points.

### 7.4 Abstention and failure attribution

| Config | test abstained (unanswerable, n=5) | test answered (answerable, n=42) | test balanced acc | not retrieved (top 20) | cut by budget |
|---|---|---|---|---|---|
| B0 | 40% | 97.6% | 68.8 | 17 | 2 |
| A | 80% | 90.5% | 85.2 | 17 | 1 |
| C | 60% | 90.5% | 75.2 | 6 | 0 |
| D full | 60% | 97.6% | 78.8 | 0 | 0 |
| D − rerank | 40% | 88.1% | 64.0 | 0 | 0 |
| E gte | 20% | 95.2% | 57.6 | 9 | 7 |

Every B0 failure is a retrieval failure (17 of 19 not in the top 20). Generation failures cannot be separated without an LLM. With 5 unanswerable test questions, abstention numbers are ±20 points per question: treat them as indicative only.

### 7.5 What the ablations and comparisons show (measured)
- **Chunk size alone barely matters here.** A, B and B0 are within ±1 point on ctx2000, with CIs spanning 0. Enforcing the model tokenizer (B) removes truncation at no measurable cost.
- **Parent/child is the first big step:** C gains +11.5 dev / +7.1 test. Small children match narrow questions inside the multi-topic handbook and runbook; parents restore the surrounding context (context category 75 → 100).
- **In D, BM25 contributes most:** removing it costs 6.2 points of ctx2000 and 7.2 of R@10 (exact 100 → 91.3, cross_doc 100 → 66.7, distractor 100 → 83.3). The metadata header is next: −3.9 ctx2000, −0.039 MRR.
- **Reranking adds ranking quality, not coverage:** D − rerank has the same ctx2000 (100) and R@10 (98.6) but MRR 0.873 vs 0.941, and worse abstention (test balanced 64 vs 79). It is 10× cheaper (0.037 vs 0.38 s p50; 0.45 vs 2.46 CPU s).
- **Rerank cost scales with unit length, not just count:** B0 reranks 10 × 512-token chunks at 8.3 CPU s/query; D reranks 10 × 128-token children at 2.5.
- **The long-context model (E) did not help:** +2.3 ctx2000 overall (dev +4.6, CI spans 0; test −2.4) and lower MRR (0.790). Ingestion was **16× slower** than B0 (1,366 s, 58 tokens/s, 14,758 CPU s for 68k tokens). Reranking E restores MRR (0.839) but 14 units overflow the reranker. Caveat: no document is longer than 873 tokens, so E's real use case (long reports) is untested.
- **Permissions:** 0 leaks in all 1,440 query runs, including BM25. The keyword path applies the same ACL filter as Qdrant, a filter that's easy to forget in hybrid systems.

## 8. Stale-first investigation (follow-up, 2026-10-19)

**Denominator (verified in code, `metrics.aggregate`):** only the 13 questions with labelled stale evidence, where an outdated and a current version both exist. "7/13 = 54%" is 7 events, i.e. 4.9% of all 144 queries.

| Config | stale-first | cross-document (9) | same thread (4) | current at rank 1 | stale inside 2000-token context |
|---|---|---|---|---|---|
| B0 | 3/13 | 3/9 | 0/4 | 9/13 | 12/13 |
| A | 2/13 | 2/9 | 0/4 | 10/13 | 11/13 |
| C | 7/13 | 4/9 | 3/4 | 4/13 | 12/13 |
| D full | 7/13 | 5/9 | 2/4 | 5/13 | 13/13 |
| E gte | 7/13 | 7/9 | 0/4 | 6/13 | 13/13 |
| E gte + rerank | 5/13 | 5/9 | 0/4 | 8/13 | 13/13 |

Findings:
1. **One document pair dominates.** 9 of 13 stale cases are the 2025 vs current expense policy. One question is 7.7 points, so the gate is underpowered.
2. **B0's 0/4 on threads is granularity, not ranking quality.** Whole-email chunks hold the old and the new message in one unit, which ties at the same rank and can never count as stale-first. Child chunks separate the messages. Across documents the gap is smaller: B0 3/9 vs D 5/9.
3. **The stale version reaches the LLM in every configuration** (11-13 of 13), B0 included. Reordering alone cannot fix staleness; the answer step needs to know which version is current.
4. **The data carries no version signal.** Only `updated_at` exists. The old policy says "Policy version 2025.1" under an "Archive" hierarchy, but no field says superseded. Of D_full's 13 questions where evidence is not at rank 1, 7 are lost to the stale version, so a freshness fix should also raise MRR.

**Proposed experiment F (not run; hypothesis):** on top of D_full.
- Dataset v2: add `version`, `effective_from`, `status: current|historical` and `doc_family` metadata to versioned documents, plus 4-6 more version pairs (not the expense policy) and ~8 historical questions whose gold answer is the old version ("What was the hotel cap in 2025?"). TH04 is one already.
- Freshness-aware rerank: within a `doc_family`, demote historical units unless the query shows temporal intent (a year, "was", "originally", "previous"). Evergreen documents untouched. In threads, use each message's date.
- Label context blocks `current` / `historical (superseded by …)`.
- Never discard old documents.
- Measure stale-first with n and a CI, separately for cross-doc and same-thread with ties counted, plus current@1, historical-question accuracy, and R@10 / MRR / ctx2000, to show freshness weighting doesn't hurt them.

## 9. Recommendation (from the measured results)

**Superseded 2026-10-22:** D was deployed before F at the user's request for maximum accuracy (DECISIONS 2026-10-22, FEAT-009). Point 2 is covered by it (children are sized in bge tokens). Point 3's stale-first condition is still open: F is the next experiment. The original recommendation follows unchanged.

1. **Keep B0 deployed for now:** no configuration passed all pre-registered gates.
2. **Fix the B0 truncation defect regardless:** size chunks with the embedding model's tokenizer (B). It removes the 13 truncated chunks with no measured accuracy change. This is ACCURACY.md plan #5.
3. **Target architecture is D** (structure-aware parent/child, contextual header, hybrid BM25 + dense, rerank). It is the only config with 100% context completeness on dev and test, and it is cheaper per query than B0 (2.5 vs 8.3 CPU s, p95 0.45 vs 1.19 s). Adopt it only after experiment F brings stale-first to ≤ B0 without lowering the other metrics. If latency matters more than ranking order, D − rerank keeps full coverage at 37 ms, but ranking and abstention get worse.
4. **Don't adopt the long-context model (E)** for this corpus: no significant gain and 16× slower ingestion on CPU. Re-test only with genuinely long documents.
5. **Before any production decision:** add an answering LLM plus judge to measure correctness, groundedness and citations. Grow the abstention set (5 test questions is too few). Add long documents (> 2k tokens).

## Run log

| Date | Run | Dataset hash | Result |
|---|---|---|---|
| 2026-10-19 | B0, B on 30 docs only | (pre-distractor) | ceiling: ctx2000 99.2 / 98.5; discarded as non-discriminative |
| 2026-10-19 | all 10 configs on 445 docs | d477ddb3e2df | tables above; no config passes all gates; D_full fails stale-first only |
| 2026-10-22 | P_production_replay: deployed `src/rag` D (`experiments/p_production/run.py`) | d477ddb3e2df | R@5 97.86, R@20 100, MRR 0.9405, ctx2000 99.2 (L16 at rank 13 vs 10), stale-first 7/13, p50 0.38 s; parity with D_full. JSON outside `results/` (compare.py unaffected); ACL applied after retrieval |
