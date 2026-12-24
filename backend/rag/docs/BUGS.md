# Bugs

## BUG-001: `rag-qdrant` always unhealthy, so compose never starts app/worker  [fixed and verified for qdrant; app/worker image build blocked by network]
- **Symptom / steps to reproduce:** `docker compose up` -> qdrant `(unhealthy)` forever. `app` and `celery-worker` wait on `service_healthy`.
- **Root cause:** healthcheck runs `curl`, which the Qdrant image doesn't ship. `/readyz` itself was fine.
- **Fix:** healthcheck uses bash `/dev/tcp` to GET `/readyz`.
- **Files touched:** `docker-compose.yml` (approved by user)
- **Tests (evidence):**
  - [x] command run inside the running container -> exit 0; `docker compose config -q` -> valid
  - [x] `docker compose up -d --no-deps qdrant` -> recreated, `Health.Status=healthy` within 10s, volume data intact (27 points)
  - [ ] full `docker compose up` with app + celery-worker started -> NOT verified: image build failed (see BUG-004)
- **Rollback:** `git revert`, or restore the `curl -f http://localhost:6333/readyz` line.

## BUG-002: Search latency ~1s from rebuilding `QdrantClient` per request  [fixed]
- **Symptom / steps to reproduce:** smoke p50 = 1054ms although embed = 17ms and the Qdrant query = 34ms.
- **Root cause:** `QdrantVectorStore.__init__` built a new `QdrantClient` (about 800ms of HTTP/SSL setup) on every instantiation. API, worker and visualizer all pay this.
- **Fix:** `_shared_client(host, port)` is `functools.cache`d in `vector_store.py`. An explicitly passed `client=` is unaffected (tests).
- **Files touched:** `src/rag/services/vector_store.py`
- **Tests (evidence):**
  - [x] smoke latency p50 1054ms -> 51ms, p95 73ms; 503 outage and recovery still pass with the shared client; 29/29
  - [x] full suite after the fix -> 75 passed
- **Rollback:** `git revert`, or restore `self.client = client or QdrantClient(host=host, port=port)`.

## BUG-004: `docker compose --build` is impractical: 744MB+ context, multi-GB CUDA torch  [open; partly mitigated]
- **Symptom / steps to reproduce:** `docker compose up -d --build`. The build context grows past 700MB, then `pip install` pulls `torch` with the full NVIDIA CUDA wheels (cudnn 553MB and more). On this link (1-3 MB/s) the build ran 22 min and died: `NameResolutionError ... files.pythonhosted.org ... incomplete-download (90.4/423.1 MB)`.
- **Root cause:** (a) no root `.dockerignore`, so `COPY . .` shipped `.venv`, `.git` and graph output, and would copy a local `.env` into the image. (b) `requirements.txt` resolves default PyPI `torch`, which includes CUDA, though the services run on CPU. The network failure itself is environmental.
- **Fix so far:** added `.dockerignore` (new file, build-time only). NOT done: a CPU-only torch install in the `Dockerfile` (for example `--extra-index-url https://download.pytorch.org/whl/cpu`). It is an infra change that needs your approval and would cut the download from GBs to ~200MB.
- **Files touched:** `.dockerignore` (new)
- **Tests (evidence):**
  - [ ] full `docker compose up -d --build` completes, app + worker healthy, smoke passes against containers -> NOT verified
- **Rollback:** delete `.dockerignore`.

## BUG-003: Search results duplicated chunk text in `source_metadata.extra`  [fixed]
- **Symptom / steps to reproduce:** any search result has `chunk_text` and `source_metadata.extra.chunk_text`.
- **Root cause:** `EmbeddingService.embed_chunks` copies the text into metadata `extra`, which is stored in the payload.
- **Fix:** `_point_to_result` pops it at read time. Stored payloads unchanged (no reindex needed).
- **Files touched:** `src/rag/services/vector_store.py`
- **Tests (evidence):**
  - [x] `test_search_result_does_not_duplicate_chunk_text` passes; smoke check "no chunk_text duplicate" passes
- **Rollback:** `git revert`.

## BUG-005: The same text was stored many times  [fixed, verified live]
- **Symptom:** 27 documents held only 12 unique texts. Search top-k was filled with copies (6× `wiki-sample-*`, 2× every smoke doc, 3× the email demo text).
- **Root cause:**
  - The only dedup key was `(source_type, source_document_id)`. Dashboard tabs 1-5 pick a random id every run and smoke runs prefix a timestamp, so the same text always looked new.
  - `raw_content_hash` existed but nothing used it, and it meant three different things: the API stored `""`, the worker hashed the title-prefixed extractor output, and the visualizer hashed the raw content.
- **Fix:**
  - One dedup key, `TransformationService.content_hash(content)`: the cleaned submitted text, the same for any source type. The worker writes the same key.
  - `services/document_service.register_document` is the single creator of document rows (API and visualizer). A duplicate gets **200** `{status: "duplicate", document_id, duplicate_of}` and nothing is queued.
  - Migration `0002` makes the column unique, so a concurrent identical submit hits `IntegrityError` and gets the 200 duplicate.
  - `scripts/dedupe_documents.py` re-keyed the legacy rows from their chunks (title prefix dropped, checked against the stored hash), then deleted 15 copies, keeping the oldest.
  - Tab 6 shows "Already ingested". The smoke script deletes the stored copy of each of its own texts before submitting.
- **Files touched:**
  - new: `src/rag/services/document_service.py`, `alembic/versions/0002_unique_content_hash.py`, `scripts/dedupe_documents.py`
  - changed: `src/rag/services/transformation.py`, `src/rag/api/{ingestion,visualizer}.py`, `src/rag/workers/tasks.py`, `src/rag/models/api.py`, `src/rag/db/models.py`, `scripts/smoke_e2e.py`, `static/live_pipeline.js`, `tests/test_ingestion_api.py`, `tests/test_db_models.py`
- **Tests (evidence):**
  - [x] 6 new tests failed before the change and pass after. Full `pytest -q` -> 81 passed.
  - [x] dedupe dry run reviewed: all 8 re-keyed smoke rows equal `content_hash` of their real source text. `--apply` -> 12 docs, 19 chunks == 19 Qdrant points, 0 duplicate hashes.
  - [x] `alembic upgrade head` -> `CREATE UNIQUE INDEX ix_documents_raw_content_hash`
  - [x] smoke `--outage` -> 35/35. New checks: same text as email or wiki -> 200 duplicate; whitespace-only re-send -> duplicate; no new rows or points.
  - [x] second smoke run -> 32/32. Doc and point counts were the same before and after (12 / 19).
  - [x] headless Chrome -> 13/13:
    - tab 6 email preset -> "Already ingested", and Verify PASS
    - edited text -> 202, completes
    - the same edited text as wiki -> duplicate
    - tab 1 wiki sample -> DUPLICATE, no new row
  - [x] search eval: the top-20 results for a broad query are 20 distinct texts.
- **Rollback:**
  - code: `git revert`
  - schema: `alembic downgrade -1`
  - data: Postgres dump `scratchpad/backup/postgres_before_dedupe.sql` (`psql -U postgres -d rag_db < dump`). Qdrant snapshot `corporate_knowledge-8951871771905971-2026-10-18-14-56-59.snapshot`, which is in the qdrant volume and copied to the same scratchpad folder; restore it via `PUT /collections/corporate_knowledge/snapshots/recover`.
- **Known limits:**
  - Same text with a new title is a duplicate, so title-only edits are ignored.
  - If doc A is edited to match doc B's text, the reply is "duplicate of B" and A keeps its old text.
  - If the original copy FAILED, the same text under a *new* id is still a duplicate. Only the original id retries.
  - ~~The visualizer keys Qdrant points by source id~~: fixed in FEAT-003. Points are keyed by the Postgres UUID, and the worker-start sweep re-keyed the 4 legacy documents.

## BUG-006: Visualizer documents with the same source id in two source types overwrote each other's vectors  [fixed, verified live]
- **Symptom / steps to reproduce:** `POST /api/v1/visualize/process` with `source_type=wiki, source_document_id=x`, then the same with `email, x` (different text). Postgres has 2 rows, but Qdrant only has points for the second. Found by the 2026-10-18 architecture review.
- **Root cause:** the visualizer chunked under `source_document_id`, so chunk ids were `x_chunk_0` for both. Point id = `uuid5(chunk_id)`, so the second upsert replaced the first document's points. FEAT-003 fixed the payload `document_id` but not the point id. The worker never had the bug because it chunks under the Postgres UUID: two copies of the pipeline had drifted.
- **Fix:** both callers now go through `services/indexing.index_document`, which always chunks under the Postgres UUID (FEAT-004).
- **Files touched:** see FEAT-004.
- **Tests (evidence):**
  - [x] `test_visualizer_same_source_id_in_two_source_types_keeps_both` failed before (`{c839…} == {3570…, c839…}`), passes after. `test_same_source_id_in_two_source_types_keeps_both_documents` covers the module.
  - [x] live (API :8001 + worker, Docker Postgres/Qdrant): wiki and email with source id `vis-collide-1792339255` -> 2 rows, 1 point each, chunk ids `<uuid>_chunk_0`. Both deleted afterwards via `DELETE /api/v1/documents/...`; sweep 0/0/0/0.
- **Rollback:** `git revert` the FEAT-004 commit. Points written by the old visualizer may already have been overwritten; re-run `/visualize/process` for those documents.

## BUG-007: DELETE succeeded while the worker was extracting or transforming  [fixed, verified live]
- **Symptom / steps to reproduce:** submit a document, then `DELETE /api/v1/documents/...` while its task is `extracting` or `transforming`. You get 200 instead of 409, and the row and task are deleted under the running worker, which then fails with "Task not found". Found by the 2026-10-18 architecture review.
- **Root cause:** two state machines. `TaskRecord.stage` moved through every stage, but `DocumentRecord.status` was written separately in 3 files and jumped `queued -> chunking -> completed`. The delete guard (`document_service._IN_PROGRESS`) reads `documents.status`, so it saw `queued` during the early stages.
- **Fix:** `TaskService` moves the task and the document together on every transition (FEAT-005).
- **Tests (evidence):**
  - [x] `test_delete_while_worker_extracting_409` failed before (200), passes after.
  - [x] live: a 164-chunk wiki doc showed `documents.status` going `queued, extracting, chunking, embedding, indexing, completed`; a DELETE during `extracting` -> 409; cleanup DELETE -> 200.
- **Rollback:** see FEAT-005.

## BUG-008: Half of each 512-token chunk is never embedded  [truncation mostly fixed; accuracy NOT improved, see update]
- **Symptom / steps to reproduce:** search accuracy eval (2026-10-18, 10 realistic docs, 38 paraphrased questions; `tests/search_accuracy/`, results in its `results/` folder). Facts near the end of a long chunk are not found: e.g. "By when must I send back my laptop after I quit?" returns the data-retention policy first, and the remote-work policy (which has the answer) comes 3rd.
- **Root cause:** `CHUNK_SIZE=512` (tiktoken) but `all-MiniLM-L6-v2` has `max_seq_length=256` wordpieces and silently truncates. Measured: the incident runbook chunk 1 is 530 wordpieces, so 276 are never embedded. In 4 of 6 failed questions the answer sat past wordpiece 254 (#9, #11, #12, #16).
- **Tried (env override only, reverted):** `CHUNK_SIZE=240 CHUNK_OVERLAP=40`. It fixed 3 of the truncation cases but caused 4 regressions, because greedy sentence packing splits sections from their headings. Net: top-1 answer chunk 32/38 -> 31/38, so this alone is not a fix.
- **Fix options (needs a decision):** (a) chunk size at most 256 wordpieces **plus** paragraph/heading-aware packing in `TokenChunker`; (b) a 384-dim model with a 512-token context (e.g. `BAAI/bge-small-en-v1.5`), which keeps `_VECTOR_SIZE`; then reindex.
- **Tests (evidence):** the baseline at 512 tokens: top-1 doc 34/38, top-1 chunk contains the answer 32/38, answer in top 3: 37/38. Every returned answer was checked by hand and was correct. Out-of-corpus questions max score 0.26 vs correct hits >= 0.31.
- **Rollback:** n/a (no code change). Live data was re-indexed at the default config.
- **Update 2026-10-18, option (b) implemented: `BAAI/bge-small-en-v1.5`** (chunking untouched: 512/50, same `TokenChunker`)
  - Verified: 384 dims, CLS pooling, `max_seq_length` = tokenizer `model_max_length` = `max_position_embeddings` = **512 incl. [CLS]/[SEP]** -> 510 content tokens. Hard positional limit; cannot be raised.
  - **Truncation not fully gone:** chunks are sized in cl100k, WordPiece runs a few % higher. Eval corpus: 2 of 12 chunks over 512 (518, 527 -> 6 and 15 tail tokens lost, vs up to 271 with MiniLM). Live corpus: 6 of 31 chunks over, longest 584 (72 lost). Now logged per batch by `EmbeddingService._warn_on_truncation`, no longer silent.
  - Files: `config/settings.py` (model + new collection `corporate_knowledge_bge_small_en_v1_5`), `models/documents.py` (`EmbeddingRecord.embedding_model`, `ReembedReport`), `services/embedding.py` (tag, `reembed`, truncation warning), `services/vector_store.py` (payload tag, `document_records`, `count_points_from_other_models`, `_scroll`), `services/indexing.py` (`reembed_all`, `reembed_document`), `scripts/reembed_collection.py`, tests in `tests/services/test_{embedding,vector_store,indexing}.py`, `tests/api/test_search.py`, plus `embedding_model=` in record helpers.
  - Tests: 11 new tests red first, then `pytest -q` -> **107 passed** (x3 runs). One earlier full run had `test_visualizer_keys_points_by_postgres_id` fail once; not reproduced in 7 reruns, cause unverified (suspect: concurrent first model load by app warmup thread + request, no lock).
  - Re-index: `scripts/reembed_collection.py` -> 22/22 docs, 0 failed, 31/31 points, 0 foreign-model points, 53 s. After the eval: 31 points == 31 chunk rows, 0 duplicates, 0 orphans.
  - **Eval (`results/2026-10-18_bge_small_chunk512.json`): top-1 answer chunk 31/38 vs baseline 32/38; top-3 35/38 vs 37; MRR 0.880 vs 0.901.** Fixed: #11 (customer data leak). Regressed from rank 1: #12 (meeting hours), #25 (desk booking). Got worse below rank 1: #8 (status page: 2 -> not in top 5), #10 (4 -> 5), #15 (3 -> 4). Improved: #29 (3 -> 2). Every remaining miss has its answer **inside** the window (checked by token position), so truncation no longer explains failures: the cause is now one vector per multi-topic chunk (e.g. #8 loses to chunk 2/2 of the same runbook).
  - Why no gain, and the next experiments: `docs/ACCURACY.md`.
  - Query instruction (BGE recommends `"Represent this sentence for searching relevant passages: "` on queries only): **not deployed**, to keep the comparison controlled. Offline check on the same collection and filters (scratchpad `prefix_check.py`; no-prefix arm reproduces the live 31/38 exactly): **33/38 top-1, 37/38 top-3**.
  - Rollback: `git revert` the change (or set `EMBEDDING_MODEL=all-MiniLM-L6-v2 QDRANT_COLLECTION_NAME=corporate_knowledge`). The old collection is untouched except that the 10 eval docs got new UUIDs during the eval; the worker's startup sweep deletes their stale points and the eval script re-ingests them.
- **Update 2026-10-19 (EXP-001, offline, no code change):** residual truncation re-measured on the 445-doc experiment corpus with the deployed chunker: **13 of 540 chunks exceed bge's 512-token window** (longest 607 WordPieces). Sizing the same 512-token chunks with the bge tokenizer (experiment B, 510 + [CLS]/[SEP]) leaves 0 truncated, with no measurable accuracy change (evidence-in-context 84.5 vs 85.3, paired CI spans 0). The cross-encoder has the same 512 limit. Fix = ACCURACY plan #5, not yet implemented. Evidence: `experiments/b_chunk512/results/2026-10-19_B{0_baseline_prod,_chunk510}.json` (`store.units_truncated_by_embedder`). Model:

## BUG-009: A new, still-empty collection made DELETE return 503 and skipped the startup sweep  [fixed, verified live]
- **Symptom:** after switching `QDRANT_COLLECTION_NAME`, `DELETE /api/v1/documents/...` -> 503 "Vector store unavailable", and the worker logged `Startup Postgres->Qdrant sync skipped: Unexpected Response: 404`. The accuracy eval could not re-ingest (its delete failed, so the resubmit was a 200 duplicate).
- **Root cause:** the collection was only created by the first upsert (`index_document`); every read/delete before that 404s.
- **Fix:** `sync_stores_on_start` and the API's startup thread call `init_collection()` first.
- **Files:** `src/rag/workers/tasks.py`, `src/rag/api/app.py`, test `tests/workers/test_tasks.py::test_worker_start_creates_a_missing_collection_before_syncing` (red first).
- **Evidence:** test red -> green; live restart: sweep ran (`missing_vectors` lists the old-collection docs), eval delete + re-ingest succeeded.
- **Rollback:** `git revert`.

## BUG-010: `embed_texts` drops a failed text, which shifts every later vector onto the wrong chunk  [fixed 2026-10-27]
- **Symptom (by reading, not observed):** when a batch fails and one text also fails alone, `embed_texts` returns one vector fewer; `embed_children` / `reembed` `zip` vectors with children, so every child after the gap gets its neighbour's vector, and the last child gets none.
- **Root cause:** `services/embedding.py::embed_texts` "Skipping irrecoverable chunk" keeps no position.
- **Fix:** `EmbeddingService._embed_by_position` returns `{index: vector}`; `embed_children` and `reembed` drop only the failed child/record. `embed_texts` keeps its signature (queries, warmup) and its docstring warns never to zip it. `reembed_document` still fails a document that loses a point (count check), on purpose: a migration must not lose data silently.
- **Files:** `src/rag/services/embedding.py`, `tests/services/test_embedding.py` (2 tests, red first).
- **Evidence:** `pytest -q` 154 passed. **Rollback:** `git revert`.

## BUG-011: `scripts/smoke_e2e.py` counted points in a hardcoded `corporate_knowledge` collection  [fixed]
- **Symptom:** 6 store-consistency checks failed (`qdrant +0`) once the configured collection changed; they had been checking the stale rollback collection since BUG-008.
- **Fix:** the collection comes from `settings.QDRANT_COLLECTION_NAME`; checks compare against the run's own point total, since points (children) >= chunk rows (parents).
- **Evidence:** 34/40 -> **40/40**. **Rollback:** `git revert`.

## BUG-012: every failed attempt marked the task and document FAILED, even with retries left; invalid input was retried 3 times  [fixed, verified live 2026-10-27]
- **Symptom:** during the 5/10/20 s backoff, `GET /tasks/{id}` showed `failed`, a re-send of the same content was accepted as a "retry" and started a second task racing the Celery retry, and an unsupported source type or schema-invalid payload was re-run 3 times (~35 s) before failing the same way. Spec Req 3.4: mark failed *after* retries are exhausted. Req 2.4: reject invalid documents.
- **Root cause:** `tasks.process_document_pipeline` called `TaskService.mark_failed` on every exception, then `self.retry`.
- **Fix:** transient error with retries left -> `update_stage(QUEUED, error=reason)` (reason kept in `tasks.error` + history; the dedup rule and delete guard see a pending task) then retry. Last retry or `ValueError` (`_INVALID_INPUT`: unknown source, pydantic `ValidationError`) -> `mark_failed` + `indexing.failed`, no retry.
- **Files:** `src/rag/workers/tasks.py`, `tests/workers/test_tasks.py` (3 tests replace the old one; 2 red first).
- **Evidence:** pytest 154 passed. Live: `docker stop rag-qdrant`, submit -> task `queued`/`queued` with `WinError 10061 ...` in `error`; `docker start rag-qdrant` -> the retry completed; test doc deleted (1 point).
- **Rollback:** `git revert`. No schema change.

## BUG-013: a chunked upload (no Content-Length) bypassed the 50MB limit  [fixed, verified live 2026-10-27]
- **Symptom:** `PayloadSizeLimitMiddleware` only read the `Content-Length` header; `Transfer-Encoding: chunked` bodies of any size were buffered into memory (Req 11.5).
- **Fix:** plain ASGI middleware: header check up front, plus a counting `receive` that raises `HTTPException(413)` once the bytes received pass the limit (an HTTPException because FastAPI turns any other error while reading the body into a 400).
- **Files:** `src/rag/api/auth.py`, `tests/api/test_ingestion_api.py` (2 tests, 1 red first).
- **Evidence:** pytest 154 passed. Live: 60 MB chunked POST -> 413 `Payload Too Large: maximum request size is 52428800 bytes.`; smoke 40/40.
- **Rollback:** `git revert`.

## BUG-014: `index_document` completed without confirming Qdrant stored the points  [fixed 2026-10-27]
- **Symptom (by reading):** Req 6.5 says the task completes only after the vector store confirms all embeddings. Only `reembed_document` checked the count; the main pipeline trusted the upsert call.
- **Fix:** `indexing._confirm_indexed(store, document_id, expected)`, used by both `index_document` (expected = embeddings written) and `reembed_document` (expected = source points). One extra `count` call per document.
- **Files:** `src/rag/services/indexing.py`, `tests/services/test_indexing.py` (1 test, red first). **Evidence:** pytest 154 passed; smoke 40/40. **Rollback:** `git revert`.

## BUG-015: `TaskStatusResponse.status` repeated the stage instead of the design's queued | processing | completed | failed  [fixed 2026-10-27]
- **Symptom:** spec design doc: `status` is the coarse state, `stage` the pipeline step. Ours returned e.g. `status: "chunking"`, so a Team 1b/1c client written to the spec would not recognise in-progress tasks.
- **Fix:** `TaskStatus` enum and `TaskStage.status` (`models/schemas.py`); the endpoint maps it. Existing consumers (smoke, dashboard) only test for `completed`/`failed`, which are unchanged.
- **Files:** `src/rag/models/{schemas,api}.py`, `src/rag/api/ingestion.py`, `tests/api/test_ingestion_api.py` (5 parametrized, 2 red first). **Evidence:** pytest 154 passed; smoke 40/40. **Rollback:** `git revert`.

## BUG-016: every chunk window repeated the previous window's last sentence, even with overlap 0  [fixed 2026-10-27]
- **Symptom:** found by Property 8 (`tests/properties/test_chunking_props.py`). `TokenChunker.windows` started the next window one sentence back before checking `chunk_overlap`, so production parents (`overlap=0`) duplicated a sentence at every boundary, and a long last sentence exceeded the configured overlap (Req 4.1). When overlap + next sentence did not fit, a window could be pure repeat.
- **Fix:** the next window starts at the end; trailing whole sentences are added back only while they fit in `chunk_overlap` **and** leave room for the next sentence.
- **Files:** `src/rag/services/chunking.py`, `tests/services/test_chunking.py::test_overlap_never_exceeds_chunk_overlap_and_zero_means_none` (red first). **Evidence:** pytest green; live eval unchanged (37/38, MRR 0.980, `results/2026-10-27_overlap_fix_ocr.json`). **Index:** documents ingested before keep the old windows until re-ingested; layout unchanged, no new collection. **Rollback:** `git revert`.

## BUG-017: empty content and an empty source id were accepted; top-level title/author/timestamp were dropped  [fixed 2026-10-27]
- **Symptom:** Property 23 needs a 422 for empty content; `""` was queued. The design-doc request (and the simulation bridge) send `title`/`author`/`timestamp` at the top level; the model ignored them, so metadata was lost (Property 1).
- **Fix:** `DocumentSubmissionRequest`: `content` must be non-blank, `source_document_id` `min_length=1`, optional top-level `title`/`author`/`timestamp`. `extraction._field` reads top level first, then `metadata` keys/aliases, for all four extractors.
- **Files:** `src/rag/models/api.py`, `src/rag/services/extraction.py`, `src/rag/api/ingestion.py`, tests in `tests/api/test_ingestion_api.py`, `tests/services/test_extraction.py`. **Evidence:** P1/P23 property tests and unit tests green. **Rollback:** `git revert`.

## BUG-018: markdown image titles became part of the URL; structured image metadata was ignored  [fixed 2026-10-27]
- **Symptom:** `![caption](url "alt")` (simulation docs) gave the URL `url "alt"`; `metadata.images` (alt, caption, surrounding_context) never reached image chunks (Req 10.1).
- **Fix:** `TransformationService._markdown_images` (URL, optional title, wiki `![[file|alt]]`) and `_with_structured_images` (merge by URL, metadata wins, metadata-only refs added).
- **Files:** `src/rag/services/transformation.py`, `tests/services/test_transformation.py` (2 new). **Rollback:** `git revert`.

## BUG-019: an inline `data:` image was copied into its chunk as `URL: data:image/png;base64,...`  [fixed 2026-10-27, found live]
- **Symptom:** first live smoke with OCR: a 640x120 PNG made 16 parent chunks / 55 points of base64 noise.
- **Fix:** `image_chunks` leaves out `URL:` for `data:` URIs.
- **Files:** `src/rag/services/chunking.py`, `tests/services/test_parent_child_chunking.py::test_inline_image_data_is_never_chunked` (red first). **Evidence:** smoke 42/42, the image document now has 1 image chunk. **Rollback:** `git revert`.

## BUG-020: Property 27 test needed a live Redis
- **Symptom:** with the Docker daemon hung (Redis unreachable), `tests/properties/test_fifo_prop.py` failed after ~2 min of "Connection to Redis lost" retries; the rest of the suite (200) passed.
- **Root cause:** `apply_async` on the real app subscribes to the Redis result backend for the task's result, even with a `memory://` producer. Breaks the rule that tests need no live services.
- **Fix:** `apply_async(..., ignore_result=True)` in the test. **Files:** `tests/properties/test_fifo_prop.py`.
- **Evidence:** the test passes in 25 s with Redis down; full suite 200 passed + this 1.
- **Rollback:** `git revert`.

## BUG-021..025: found by the adversarial live test `scripts/harsh_e2e.py` (55/61 -> 63/63)  [fixed 2026-10-28]
- **BUG-021 NUL byte failed the whole document.** Postgres text cannot hold `\x00`; the chunk insert raised `ValueError`, which the worker treats as invalid input (no retry, FAILED). Fix: `TransformationService.clean_html/clean_markdown` and the title drop NUL (the content hash of NUL-free text is unchanged); `register_document` drops it from the title.
- **BUG-022 documents over ~1 MB never indexed.** All points went in one upsert; a 1.4 MB document was a 40 MB request, Qdrant's limit is 32 MB (retried 3 times, then FAILED after 429 s). Fix: `upsert_document_embeddings` writes batches of 256 points. Live: the same document now completes in 93 s.
- **BUG-023 search results carried the source's raw HTML and image data.** `metadata.extra.raw_html` (the bridge sends it for every email) and `extra.images` (data: URIs from connectors) were copied into every point payload, so each result's `source_metadata` was 19 KB: wasted context for team 1-B (128k ceiling). Fix: `_PAYLOAD_EXCLUDED_EXTRA` in `vector_store._record_to_point`. Points written earlier keep it until re-ingested.
- **BUG-024 whitespace-only query returned 200 with arbitrary results.** Fix: `SearchRequest` validator, 422.
- **BUG-025 ticket with `priority` null or a number crashed extraction** (`AttributeError` on `.upper()`), retried 3 times, then FAILED. Fix: `str(priority or "normal")`.
- **Files:** `src/rag/services/{transformation,document_service,vector_store,extraction}.py`, `src/rag/models/api.py`; tests red first: `tests/services/test_transformation.py::test_nul_bytes_are_removed_everywhere_postgres_stores_text`, `tests/services/test_vector_store.py::{test_large_documents_are_upserted_in_batches,test_point_payload_drops_source_copies_search_would_return}`, `tests/api/test_search.py::test_search_rejects_invalid_input[body3]`, `tests/services/test_extraction.py::test_ticket_priority_of_any_type_does_not_crash`.
- **Evidence:** pytest 234 passed; smoke 42/42; harsh 63/63 (with `--big`). **Rollback:** `git revert`; no schema or collection change.
- **Known limit, not fixed:** CJK/Arabic text is stored intact but not searchable by those words (bge-small-en and the BM25 tokenizer are English-only; a multilingual model needs a new collection).

## BUG-026..028: found by the infrastructure chaos test `scripts/chaos_e2e.py` (9/13 -> 15/15)  [fixed 2026-10-28]
- **BUG-026 Redis down at submit lost the document for good.** `apply_async` hung 60 s+ (no broker socket timeouts; every publish also subscribed to the unused Redis result backend), then failed after the row and task were committed: the document stayed `queued` with nothing in the queue, and every re-send answered `duplicate`. Fix: broker `socket_timeout` 10 / `socket_connect_timeout` 5, a short publish retry policy, `task_ignore_result` (status lives in Postgres); `submit_document` catches `OperationalError`, marks the task FAILED and answers 503 + `Retry-After: 30`, so a re-send is a retry. Live: 503 in 8.7 s, re-send 202 -> completed.
- **BUG-027 a broker outage turned a stored document or a delete into a 500 once any webhook subscriber existed.** `webhook_service.emit` called `send_task` unprotected from `register_document` / `delete_document`. Fix: dispatch errors are logged and recorded in the delivery row's `last_error`; `emit` never raises for them.
- **BUG-028 a worker killed mid-task left the document stuck mid-stage** (delete 409, re-send `duplicate`). Celery redelivers an unacked task only after the Redis visibility timeout (default 1 h), and kombu runs that restore only from the async event loop, which the Windows `-P solo` worker never runs (measured: not restored after 150 s at a 60 s timeout). Fix: `CELERY_VISIBILITY_TIMEOUT_SECONDS` (default 900) in `broker_transport_options`, plus a worker thread (`tasks._restore_orphaned_tasks`, started at `worker_ready`) that calls kombu's `restore_visible` every 30 s (kombu's Redis mutex prevents double restores). Live (timeout 60): redelivered and completed 83 s after the restart, then deletable.
- **Files:** `src/rag/workers/{celery_app,tasks}.py`, `src/rag/api/ingestion.py`, `src/rag/services/webhook_service.py`, `src/rag/config/settings.py`; tests red first: `tests/api/test_ingestion_api.py::test_queue_down_at_submit_is_a_503_and_the_document_can_be_resent`, `tests/services/test_webhook_service.py::test_emit_never_raises_when_the_queue_is_down`, `tests/celery/test_celery_queues.py::test_broker_calls_fail_fast_and_crashed_tasks_come_back`.
- **Evidence:** pytest 237 passed; chaos 15/15; smoke 45/45 (with `--outage`); harsh 69/69 (`--big --webhooks`). **Watch out:** a single task running longer than the visibility timeout gets a second, parallel run; raise the setting if documents ever take > 15 min. **Rollback:** `git revert`.

## BUG-029..032: found by the manager onboarding end-to-end test `scripts/managers_e2e.py` (111/118 -> 119/119)  [fixed 2026-11-01]
- **BUG-029 with Redis down, a manager clicking Allow waited 65 s and got a 500; a document delete with a webhook subscriber did the same** (the delete was committed, so a client retry got 404). Root cause: `celery_app.send_task` subscribes to the Redis result store before publishing unless `ignore_result=True` is passed per call; the app-wide `task_ignore_result` (BUG-026) only covers `apply_async`. The subscription retries ~60 s, then raises `RuntimeError`, which the `OperationalError` handlers (BUG-027) do not catch. Fix: `ignore_result=True` on both `send_task` calls (`api/connect.py` first sync, `services/webhook_service.py` delivery). Live: callback 303 in 9.5 s and delete 200 in 4.2 s with Redis stopped (old code reproduced: 500 after 63.9 s).
- **BUG-030 a document deleted while its re-index job waited in the queue logged two ERROR tracebacks per document** ("Task with ID ... not found", raised again inside the failure handler by `mark_failed`). Nothing was corrupted, but a routine delete during a sync looked like a pipeline failure. Fix: `process_document_pipeline` skips a job whose task row is gone (info log, `{"status": "skipped"}`).
- **BUG-031 an app whose access was revoked still showed a green "Connected" to the manager;** only a tooltip on the admin table said the sync failed, so nobody would ask the manager to reconnect. Fix: a connected step whose last sync failed shows "The last sync failed" + "Reconnect X" and does not count as done; the admin table shows "sync failed"; a new install clears the old failure (a token refresh keeps it).
- **BUG-032 the manager page was unreadable on a phone** (375 px: the description squeezed to a one-word column under "Connected as ..."). Fix: below 520 px each step stacks (name and description full width, the status or button under them). Checked in the browser at 375 px: no horizontal scroll.
- **Files:** `src/rag/api/connect.py`, `src/rag/services/{connection_service,webhook_service}.py`, `src/rag/workers/tasks.py`, `static/visualiser/connect.js`; tests red first: `tests/api/test_connections_api.py::{test_the_first_sync_is_queued_without_waiting_on_the_result_store,test_an_app_whose_last_sync_failed_asks_the_manager_to_reconnect}`, `tests/services/test_webhook_service.py::test_emit_never_waits_on_the_result_store`, `tests/workers/test_tasks.py::test_a_job_whose_document_was_deleted_while_queued_is_skipped_quietly`.
- **Evidence:** pytest 297 passed; managers_e2e 119/119 (50 managers). **Rollback:** `git revert`; no schema change.

## BUG-033: chaos check "high priority overtakes a default backlog of 8" was flaky (1, 2, 1)  [fixed 2026-11-01, test only]
- **Root cause:** `scripts/chaos_e2e.py` counted completed backlog items after its 1 s poll saw the urgent task finish, then made 8 more GETs; short items finishing in that gap were counted as "before". The worker's order was right: by completion timestamps at most 1 default ran first in every run (14 repeats across old and new settings, plus a busy worker with 20 queued).
- **Fix:** compare each item's `updated_at` with the urgent task's. No product change (`worker_disable_prefetch` tried and reverted: not needed).
- **Evidence:** chaos_e2e **15/15**. **Rollback:** `git revert`.
