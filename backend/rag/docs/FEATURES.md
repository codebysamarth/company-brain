# Features

## FEAT-001: Semantic search `POST /api/v1/search`  [done and verified live (venv + Docker datastores); full-compose run not done]
- **Goal / approach:** Req 7. Embed the query, run filtered cosine search in Qdrant, return ranked chunks. Auth via `X-API-Key`; 422 on bad input; 503 + `Retry-After: 30` when Qdrant is unavailable. One router (`api/search.py`) reusing `EmbeddingService`, `QdrantVectorStore.search_similar` and the existing `SearchRequest`/`SearchResponse` models.
- **Files touched:** `src/rag/api/search.py` (new), `src/rag/api/app.py`, `src/rag/models/api.py` (`query` min_length=1), `src/rag/services/vector_store.py`, `tests/test_search.py` (new)
- **Tests (evidence):**
  - [x] `pytest tests/test_search.py` -> 13 passed (ranking, 3 filters, top_k, 422s, 401, 503, real-model retrieval)
  - [x] full `pytest -q` -> 75 passed (62 existing + 13 new)
  - [x] live smoke (venv API + worker vs Docker postgres/redis/qdrant) -> 29/29: 8 docs ingested, 7-stage history, pg chunks == qdrant points, re-ingest replaces, search ranking and filters, 503 on `docker stop rag-qdrant` and recovery
  - [x] latency -> p50 51ms, p95 73ms over 20 queries (SLA 2s)
  - [ ] same smoke against the full `docker compose` stack -> NOT verified: app/worker image build failed on network (BUG-004). The code path is identical to the venv run, only the process hosting differs.
- **Rollback:** `git revert` the commit. No schema or data changes. Removing the router line in `app.py` disables the endpoint on its own.

## FEAT-002: Dashboard tab 6 "Live Pipeline & Search" (demo only)  [done and verified in headless Chrome]
- **Goal / approach:** check the real production path by hand. Tabs 1-5 call the synchronous `/visualize/*` shortcuts. Tab 6 calls the real API: submit (`POST /api/v1/documents`, 202), poll `GET /api/v1/tasks/{id}` and light each of the 7 stages, verify that the Postgres `chunk_count` equals the Qdrant points (search filtered by `document_id`), run `POST /api/v1/search` with every filter, and run 10 contract checks (401/422/404/200). It is a separate module (`static/live_pipeline.js`) that reuses the page globals `API_BASE`, `escapeHtml` and `SAMPLES`.
- **Files touched:** `static/live_pipeline.js` (new), `tests/pipeline_visualisation.html` plus its identical copy `static/pipeline_visualisation.html` (tab button, `#step6` section, `switchTabOnly` loop to 6, stepper wrap, module loader)
- **Tests (evidence):**
  - [x] headless Chrome via CDP (scratchpad `drive_tab6.mjs`), 15/15: render and tab switching, 202 on the high queue, 7 stages lit, PASS on stores agreeing, document_id/source_type/date filters, empty state, 422 shown, contract checks 10/10, tab 4 regression, no JS exceptions
  - [x] `--outage` run: UI shows HTTP 503 + `Retry-After: 30` after `docker stop rag-qdrant`, then 200 after restart
  - [x] `pytest -q` -> 75 passed (backend unchanged)
- **Update 2026-10-18 (BUG-005):** a 200 duplicate reply shows "Already ingested: duplicate of X" and auto-verifies the stored copy. Headless check 13/13.
- **Update 2026-10-18 (FEAT-003):** a Delete button in the storage-check card, and 2 more contract checks (delete 401/404, 12 total). The Verify source-id fallback was removed because every point is now keyed by the Postgres UUID.
- **Rollback:** delete `static/live_pipeline.js` and the loader `<script>` line in both HTML copies. Tabs 1-5 don't depend on it.

## FEAT-003: Delete a document from both stores, and keep them in sync  [done and verified live]
- **Goal:** a document removed from Postgres must also disappear from Qdrant, whether it goes through the API or someone deletes the row by hand (psql/pgAdmin). Deletes are rare, so correctness matters more than speed.
- **Approach:**
  - `DELETE /api/v1/documents/{source_type}/{source_document_id}` (`X-API-Key`; `:path` so ids containing `/` work) -> `document_service.delete_document`.
  - It deletes from **Qdrant first, then Postgres** (chunks and tasks cascade), and returns 200 `{status: "deleted", document_id, source, chunks_deleted, points_deleted}`.
  - Errors: 404 unknown, 409 while the pipeline is writing it, 503 + `Retry-After: 30` if Qdrant is down (Postgres untouched), 401 no key, 422 bad source_type.
  - `document_service.sweep_orphans` deletes Qdrant points whose Postgres row is gone. It runs on every Celery worker start (`worker_ready`) and on demand with `scripts/sweep_orphans.py`.
  - The visualizer now keys points by the Postgres UUID like the worker. The sweep re-keyed the legacy source-id points (one-off branch, marked `# ponytail:`).
  - Tab 6: a "Delete from Qdrant + Postgres" button (with a confirm dialog). It then re-checks both stores: a second DELETE must return 404 and the Qdrant point count must be 0.
- **Files touched:**
  - new: `scripts/sweep_orphans.py`
  - changed: `src/rag/services/{document_service,vector_store}.py` (`delete_documents`, `count_document_points`, `rekey_document`, `document_ids`), `src/rag/api/{ingestion,visualizer}.py`, `src/rag/workers/tasks.py`, `src/rag/models/{api,documents}.py` (`DocumentDeletedResponse`, `SweepReport`), `scripts/{smoke_e2e,dedupe_documents}.py`, `static/live_pipeline.js`, `tests/test_ingestion_api.py`
- **Tests (evidence):**
  - [x] 7 new tests (delete removes both stores, slash id, 404/401/422, 409 while running, 503 keeps the row, sweep follows Postgres, visualizer keys by UUID). Full `pytest -q` -> **88 passed**.
  - [x] worker restart log: `Startup Postgres->Qdrant sync: rekeyed [06-implementation-plan, email-sample-3084, ticket-sample-6036, wiki-sample-3925]`. A later `scripts/sweep_orphans.py` run -> all 0.
  - [x] smoke `--outage` -> **43/43**. New checks: DELETE 200 with counts, row + chunks + tasks gone, points 0, second DELETE 404, no key 401; manual SQL delete leaves orphan points, the sweep removes them (deleted 1), stores in sync.
  - [x] headless Chrome (scratchpad `drive_delete.mjs`) -> **13/13**: ingest, Verify PASS, Delete (confirm shown), "PASS: removed from both stores", Postgres count back to 12, contract checks 12/12, no JS errors.
  - [x] live totals afterwards: 12 docs, 19 chunks == 19 Qdrant points.
- **Rollback:** `git revert`. No schema change. Deleted data is gone, and the only restore is the backups in the scratchpad `backup/` folder (BUG-005), which predate this change. The re-key is a payload-only change; to undo it, set `document_id` back to the source id with `set_payload`.
- **Known limits:**
  - A worker that passed the in-progress check could still upsert after the delete. The next worker-start sweep removes those points.
  - Between a manual SQL delete and the next sweep, the orphan vectors are still searchable. Run `scripts/sweep_orphans.py` right after a manual delete.
  - The sweep scrolls every point's payload (O(points)). `client.facet("document_id")` is the upgrade path for a big collection.

## FEAT-004: One indexing module for the worker and the visualizer (architecture deepening)  [done, verified live]
- **Goal:** normalize -> chunk -> chunk rows -> embed -> Qdrant points was written twice (`workers/tasks.py`, `api/visualizer.py /process`), and the copies had drifted (BUG-006). Candidate 1 of the 2026-10-18 architecture review.
- **Approach:**
  - New `src/rag/services/indexing.py`. `index_document(db, store, document_id, text, metadata, *, chunker, on_stage)` runs every stage for an already-registered row, is the only writer of chunk rows and points, and reports stages through `on_stage`. `preview_document(...)` runs the same stages in memory and writes nothing. The result type is `IndexedDocument` (`models/documents.py`).
  - Worker = Celery adapter: extract, `index_document` with `on_stage = TaskService.update_stage`, and retry. One `session_scope` per run; the module and `update_stage` commit at each stage, so polling still sees progress.
  - Visualizer = preview adapter: register, then `index_document` (stored) or `preview_document` (preview only, duplicate, or failed store). Stored runs now use the worker's write order (rows, then points, then COMPLETED). A failed store leaves the row FAILED via the new `document_service.mark_failed`.
  - Deleted: the legacy `process_document_task` alias and its Celery routes (no callers; it put a source id into `tasks.document_id`), the nullable `document_id` mode in the worker (`document_id or source_doc_id`), the worker's second write of `raw_content_hash` (`register_document` already sets the same value), and the duplicate collection-stats block in the visualizer.
- **Files touched:** new `src/rag/services/indexing.py`, `tests/test_indexing.py`. Changed `src/rag/workers/{tasks,celery_app}.py`, `src/rag/api/visualizer.py`, `src/rag/services/document_service.py` (`mark_failed`), `src/rag/models/documents.py` (`IndexedDocument`), `tests/test_ingestion_api.py` (e2e now registers its row the real way; 2 visualizer tests), `tests/test_celery_queues.py`.
- **Tests (evidence):**
  - [x] TDD: 6 new tests, red first (module missing; collision test failed). Full `pytest -q` -> **94 passed** (88 before).
  - [x] live smoke `scripts/smoke_e2e.py http://127.0.0.1:8001` against the new code (venv API + worker, Docker stores) -> **40/40** (the `--outage` checks were not run). Worker-start sweep: all 0.
  - [x] live visualizer check (BUG-006 evidence).
- **Rollback:** `git revert`. No schema or data change. Messages already queued under `process_document_task` (none were found) would fail with "unregistered task".
- **Update (FEAT-005):** `on_stage` and `document_service.mark_failed` are gone. `index_document` now takes a `task_id`, and `TaskService` moves the document status too.
- **Known limits:** the worker holds one DB connection for the whole run, embedding included. `doc.status` still skips EXTRACTING/TRANSFORMING/EMBEDDING/INDEXING, so the delete guard can miss an early-stage worker (review candidate 2, not done here).

## FEAT-005: One document lifecycle: task stage and document status move together (architecture deepening)  [done, verified live]
- **Goal:** one place owns state transitions, so readers of `documents.status` (delete guard, dedup retry rule, sweep) see the real stage. This is also the single hook point the webhook phase needs. Candidate 2 of the 2026-10-18 architecture review. It fixes BUG-007.
- **Approach:**
  - `TaskService` (`services/task_service.py`) is now the only writer of `tasks.stage` and `documents.status`. `create_task` sets both to QUEUED; `update_stage` and `mark_failed` set both, in one commit. `create_task` requires an existing document row; `update_stage` takes a `TaskStage` only (no strings).
  - `index_document(db, store, task_id, text, metadata)` takes the task instead of a `document_id` + `on_stage` callback. The callback only ever had one real caller, so the extra hook bought nothing. It derives the document from the task and calls `TaskService.update_stage` itself.
  - Removed: `document_service.mark_failed`, the status write in `register_document`, the status writes in `index_document`, and the worker's `document_id` Celery kwarg (the API no longer sends it).
  - The visualizer creates a task for every stored run, so every indexing run has a task and history (visible in `/visualize/db-tables`).
  - `scripts/run_simulation_ingestion.py` creates a document row before its task (3 lines).
- **Files touched:** `src/rag/services/{task_service,indexing,document_service}.py`, `src/rag/workers/tasks.py`, `src/rag/api/{ingestion,visualizer}.py`, `scripts/run_simulation_ingestion.py`, `tests/{test_task_service,test_indexing,test_ingestion_api}.py`
- **Tests (evidence):**
  - [x] TDD: 11 red before the change (new lifecycle assertions plus the BUG-007 regression). Full `pytest -q` -> **96 passed** (94 before).
  - [x] live smoke on :8001 (new API + worker, Docker stores) -> **40/40**; worker-start sweep all 0.
  - [x] live lifecycle check (BUG-007 evidence). The scratchpad has `live_lifecycle.py`.
- **Rollback:** `git revert`. No schema or data change. A queued message still carrying `document_id=` would fail with an unexpected-kwarg TypeError, so drain the queues first.
- **Known limits:**
  - `tasks.document_id` is still nullable in the schema. The service enforces it; making it NOT NULL needs a migration (not done).
  - Re-sending changed text for a document that is mid-ingest starts a second task that races the first (`register_document` doesn't check for in-progress). Proposed fix: return 409 there, like DELETE.

## FEAT-006: Search accuracy: bge query instruction + cross-encoder reranking (docs/ACCURACY.md plan #1 and #2)  [done, verified live]
- **Goal:** better top-1 search accuracy without losing indexed material. Plan items #1 and #2 from `docs/ACCURACY.md`, scheduled for 2026-10-19.
- **Approach:**
  - `EmbeddingService.embed_query` prepends the bge query instruction (queries only; chunks unchanged, no re-index).
  - New `services/retrieval.py`: `search(query, top_k, filters)` fetches `max(top_k, RERANK_CANDIDATES)` dense candidates, then `Reranker` re-scores them with `RERANKER_MODEL`, sorts and keeps `top_k`.
  - `api/search.py` and `/visualize/search` both call it. `app.py` pre-warms the reranker.
  - Settings `RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2`, `RERANK_CANDIDATES=10`.
  - `embedding.load_model` is the shared mock-aware model cache.
- **Files touched:** `src/rag/services/{embedding,retrieval}.py`, `src/rag/api/{search,visualizer,app}.py`, `src/rag/config/settings.py`, `tests/services/{test_embedding,test_retrieval}.py`, `tests/api/test_search.py`, result `tests/search_accuracy/results/2026-10-19_bge_prefix_rerank_minilm10.json`.
- **Tests (evidence):**
  - [x] TDD: 7 new tests red first (`ModuleNotFoundError: src.rag.services.retrieval`, missing `embed_query`). Full `pytest -q` -> **114 passed** (107 before).
  - [x] Offline comparison (scratchpad `rerank_check.py`, live collection): see the ledger rows.
  - [x] Live eval through the API + worker: top-1 **37/38** (was 31), top-3 38/38, MRR 0.987.
  - [x] Integrity after the eval: 22 docs, 31 chunks == 31 points, 0 orphans, 0 foreign-model points.
  - [x] Latency: search p50 1.66 s, max 2.5 s (12 calls, top_k 10).
- **Rollback:** `git revert` the commit. No schema, data or collection change, and nothing to re-index. Restart the API afterwards.
- **Known limits:**
  - ~1.7 s per search on CPU.
  - The reranker truncates query + chunk at 512 WordPieces.
  - The score is not calibrated (correct hits as low as 0.0005), so don't threshold it.
  - Untested on a corpus large enough to push answers past dense rank 10.

## FEAT-007: Retrieval experiment harness and EXP-001 (five architectures + D ablations)  [done, measured]
- **Goal:** the user's experiment plan: compare A 256 / B 512 / C parent-child / D contextual hybrid / E long-context against the deployed baseline, with a versioned question bank and gold labels.
- **Approach:** `experiments/` (offline, separate from `src/rag`). See `experiments/README.md`. Dataset v1: 30 labelled docs + 415 frozen simulation distractors, 144 questions in 11 categories, quote-based gold (`gold_v1.json`), dev/test split. Harness: production ingestion + structure-aware sections, per-config Qdrant local index (+ BM25), production embed/rerank, fixed context budget, metrics, paired bootstrap, gate check (`compare.py`).
- **Files:** `experiments/**` (new), `docs/EXPERIMENTS.md` (new). No change under `src/` or `tests/`.
- **Evidence:** 10 configs ran on dataset hash d477ddb3e2df. Results JSONs in `experiments/*/results/2026-10-19_*.json`, tables in `experiments/summary.md` and docs/EXPERIMENTS.md. D_full ctx2000 100% vs B0 85.3% (dev +17.2 [+9.2, +25.3], test +9.5 [+2.4, +19.0]). B0 truncates 13/540 chunks. 0 permission leaks.
- **Rollback:** delete `experiments/` and `docs/EXPERIMENTS.md`. Nothing deployed changed.
- **Known limits:** no LLM (correctness, groundedness and citations not measured); small abstention set (5 test); no long documents; stale gate n=13. Experiment F (freshness) is proposed in docs/EXPERIMENTS.md §8.

## FEAT-008: Webhooks, completion events, batch event, document status endpoint (Req 8, 3.5, 1.5)  [done, verified live]
- **Goal:** close the 1A spec gaps: webhook registration and HMAC-signed delivery with retries (8.1-8.6), events on indexing completion / permanent failure (3.5), a batch completion event (1.5), `GET /api/v1/documents/{document_id}`.
- **Approach:** `services/webhook_service.py` (register/list/unregister, `sign`, `emit` -> `WebhookDeliveryLog` rows -> `deliver_webhook` Celery task, `attempt_delivery` with 1/2/4/8/16 s retries then unhealthy); `api/webhooks.py`; events from `document_service` (created/updated/deleted) and the worker (`indexing.completed`, `indexing.failed` on the last retry only, guarded by `_notify`); `SourceExtractor.extract_batch`; task status now includes `document_id`. Models: `DocumentResponse`, validated `WebhookRegistrationRequest`, `WebhookPayload.task_id`, `BatchCompletionEvent`, `BatchExtractionResult`, `WebhookAttempt`. Migration `0003_webhook_secret` (`secret_hash` -> `secret`).
- **Files:** `src/rag/services/{webhook_service,document_service,extraction}.py`, `src/rag/api/{webhooks,ingestion,app}.py`, `src/rag/workers/tasks.py`, `src/rag/models/{api,documents}.py`, `src/rag/db/models.py`, `alembic/versions/0003_webhook_secret.py`, tests `tests/services/test_webhook_service.py`, `tests/api/test_webhooks_api.py`, `tests/workers/test_tasks.py`, `tests/services/test_extraction.py`, `tests/db/test_db_models.py`.
- **Tests (evidence):** new tests red first; full `pytest -q` -> 133 passed after this change, **142 passed** at session end. Live (2026-10-22): `alembic upgrade head` -> 0003; local receiver got `document.created` (first reply 500 -> retried with the identical body and signature, then 200), `indexing.completed` (with task_id), `document.deleted`; every signature verified with the secret. `GET /documents/{id}` 200 then 404 after delete; webhook DELETE 204, list `[]`.
- **Rollback:** `alembic downgrade -1` (renames `secret` back to `secret_hash`; stored secrets become meaningless), then `git revert`. Restart API + worker.
- **Known limits:** no re-enable endpoint for unhealthy subscribers; `document.created` carries no task_id (emitted before the task exists); secrets are plaintext at rest; the batch event is a log line (no batch API exists to attach it to).

## FEAT-009: Experiment D in production: parent/child chunks, contextual header, hybrid dense + BM25, parent results  [done, verified offline and live]
- **Goal:** "a final proper embedding architecture which gives us maximum accuracy": deploy EXP-001's best config, D_full.
- **Approach:** `TransformationService.sections` (heading split, experiment rules); `ParentChildChunker` (parents = `TokenChunker(CHUNK_SIZE, 0)` per section, children = 128/16 bge-token windows with `title > heading | source | date` header); `EmbeddingService.embed_children`; collection `corporate_knowledge_bge_small_hybrid_v1` with `dense` + `bm25` (IDF) vectors; `QdrantVectorStore.search_hybrid` (both sides filtered, RRF k=60); `retrieval.search` reranks the top 10 children's `embedded_text`, then one result per parent. `EmbeddingRecord` gains `chunk_text` / `embedded_text` (no more `metadata.extra["chunk_text"]`). The worker and the API create the collection at start.
- **Files:** `src/rag/config/settings.py`, `src/rag/models/documents.py`, `src/rag/services/{transformation,chunking,embedding,vector_store,retrieval,indexing}.py`, `src/rag/api/{visualizer,app}.py`, `src/rag/workers/tasks.py`, `scripts/smoke_e2e.py` (collection from settings; points >= chunks), `experiments/p_production/run.py` (new), tests `tests/services/{test_parent_child_chunking (new),test_vector_store,test_retrieval,test_embedding,test_indexing}.py`, `tests/api/{test_search,test_ingestion_api}.py`, `tests/models/test_models.py`, `tests/workers/test_tasks.py`.
- **Tests (evidence):**
  - [x] `pytest -q` -> **142 passed** (new: 6 chunking, BM25 exact-id, filters on both sides, parent dedupe, rerank head/tail, collection at worker start).
  - [x] Offline replay of the deployed code on dataset v1 (`experiments/p_production/replay_2026-10-22.json`): R@5 97.86, R@20 100, MRR 0.9405, ctx2000 99.2, stale-first 7/13, p50 0.38 s (D_full: 97.86 / 100 / 0.9407 / 100 / 7/13).
  - [x] Live eval `tests/search_accuracy/results/2026-10-22_hybrid_parent_child_D.json`: top-1 document **38/38**, top-1 answer chunk 37/38, top-3 37/38, MRR 0.980 (was 37 / 38 / 0.987). Out-of-corpus best scores ~1e-5.
  - [x] `scripts/smoke_e2e.py` **40/40**, search p50 313-400 ms, p95 372-511 ms. Visualizer process/search/status OK.
- **Rollback:** `git revert`; the code's default collection returns to `corporate_knowledge_bge_small_en_v1_5` (untouched, flat layout, 31 points). Documents ingested after the switch exist only in the new collection: re-ingest them (dedup: delete through the API first). The new collection can be dropped.
- **Known limits:** stale-first 7/13 (experiment F); the taxi-receipt question needs arithmetic (answer rank 4); no ACL; the dashboard's chunk/embedding cards now show parents vs children (counts differ); old collections can only be re-ingested, not re-embedded.

## FEAT-010: Image analysis (OCR): the text written on an image is chunked and searchable (Req 10.1-10.4)  [done, verified live]
- **Goal:** the user: "see to it that image is also analysed like write on it ... we want image as well". Chosen mode: OCR only.
- **Approach:** `services/image_analysis.analyze(refs)` (one function): `data:` URIs read inline; `http(s)` only for `IMAGE_FETCH_ALLOWED_HOSTS` (SSRF guard), no redirects, `image/*`, <= `IMAGE_MAX_BYTES`, timeout; unreachable hosts retried 3x with backoff (`extraction.retry_with_backoff`, Req 1.4). RapidOCR (ONNX, CPU) cached per process; lines with score >= `OCR_MIN_CONFIDENCE` kept. Any failure: logged, `ocr_text=None`, the document still indexes. Runs in `indexing._normalize` (TRANSFORMING), so the worker and the visualizer preview both get it. `image_chunks` adds `Text in image: ...` and windows image text like body text; children window image parents too (special case removed). Chunks stay `IMAGE_DERIVED`, embedded with bge (10.3).
- **Files:** `src/rag/services/image_analysis.py` (new), `src/rag/models/documents.py` (`ImageReference.ocr_text`), `src/rag/config/settings.py` (4 settings), `src/rag/services/{indexing,chunking}.py`, `requirements.txt` (`rapidocr==3.10.0`, `onnxruntime==1.31.1`), `Dockerfile` (libs, model warm-up), `docker-compose.yml` (`extra_hosts`), `scripts/smoke_e2e.py` (image check), tests `tests/services/test_image_analysis.py` (11), `test_parent_child_chunking.py`, `test_indexing.py`.
- **Tests (evidence):**
  - [x] pytest (real RapidOCR reads a generated PNG; allowlist, size, content type, 3 retries, failure isolation; long OCR text windowed).
  - [x] Smoke: a code word present only as pixels is found by search as `image_derived` (42/42).
  - [x] OCR on the 31 simulation PNGs: word recall **134/134 (100%)**, all 31 titles fully read; ~5 s per 900x560 image on this CPU.
- **Known limits:** OCR only (no captioning of pictures without text); ~5 s CPU per image at ingestion; the error per image is only logged; documents ingested before keep their no-OCR image chunks until re-ingested.
- **Rollback:** `git revert`; drop the 2 requirements. No schema or collection change.

## FEAT-011: Property tests for all 27 correctness properties of the 1a design (hypothesis)  [done]
- **Goal:** the user listed Properties 1-27 and asked for tests of all of them.
- **Approach:** `tests/properties/` (17 tests, 25 examples each, no deadline): real extraction, transformation, chunking, Celery task (`apply()`, retries inline), SQLite, in-memory Qdrant, FastAPI TestClient, kombu `memory://` broker; a hashed bag-of-words encoder and a word-overlap reranker replace the models for speed; P12 uses the real bge model. Deviations stated in docstrings: P8 overlap on `TokenChunker` (production parents use 0); P6 counts transient failures (`ValueError` input fails at once, BUG-012); P15 `top_k > 100` is a 422, not capped.
- **Found:** BUG-016 (chunk overlap). **Files:** `tests/properties/*`, `requirements.txt` (`hypothesis==6.170.12`). **Evidence:** full suite 198 passed in ~2.2 min. **Rollback:** delete the folder.

## FEAT-012: Demo dashboard shows every feature (14 live cards)  [built; live walkthrough pending]
- **Goal:** the user: "a demo, visualisation like that visualisation dashboard ... all of these features, help me visually represent to the person on the other end".
- **Approach:** the one dashboard (`/`) grows from 9 to 14 cards, each calling the real API. Fixed stale cards (written before experiment D): chunk card shows parents with their children and headers; embedding card pairs each child with its own point and reads Qdrant's named vectors (`dense` heat map + `bm25` weights labelled with their words via a JS copy of `_terms`/crc32); similarity runs over children. New: Images (OCR text beside the picture, from an in-browser generated notice whose facts exist only as pixels), Guardrails (8 real refusals: duplicate, 422s, 401s, 404), Webhooks (registers a subscriber at a demo receiver `/api/v1/visualize/webhook-sink`, verifies each HMAC in the browser), Outage (live Qdrant light; 503 + Retry-After; task back to queued with the reason, then completed), Delete (before/after counts, 404). Live card: priority choice and a stage timeline. The JS moved to `static/visualiser/{core,cards_pipeline,cards_features,wizard}.js` (the HTML would have passed 1000 lines).
- **Backend:** `/visualize/process` returns `document.images` (url, alt, caption, ocr_text) and `document.sections`; `/visualize/webhook-sink` POST/GET/DELETE keeps the last 50 deliveries in memory (no auth, demo only, like the rest of `/visualize`).
- **Files:** `src/rag/api/visualizer.py`, `static/pipeline_visualisation.html`, `static/visualiser/*.js` (new), `tests/api/test_ingestion_api.py` (+2).
- **Tests (evidence):** [x] Full suite 201 passed (incl. BUG-020 fix). [x] 2 new API tests (images + sections; sink keeps body and signature byte for byte). [x] `node --check` on the 4 scripts. [ ] Headless walkthrough of the 14 cards: blocked, the Docker daemon hung (Qdrant unresponsive, `docker restart` failed) on 2026-10-27.
- **Rollback:** `git revert`; delete `static/visualiser/`. A demo subscriber left registered only receives events; remove it on the Webhooks card or `DELETE /api/v1/webhooks/{id}`.

## FEAT-013: Search API for team 1-B over a Cloudflare quick tunnel (their client contract)  [done, verified live 2026-10-28: see FEAT-015]
- **Goal:** the user: "setup cloudflare tunneling, cause i have to give search api to the next team 1-b". 1-B's client sends `POST {SEARCH_API_URL}/search` with `{"query", "context", "filters"}` and reads `{"results", "total_count"}`.
- **Approach:**
  - **Contract:** `SearchRequest` now takes `context` (≤4000 chars, accepted, not used for ranking) and a nested, typed `filters: SearchFilters` (`source_type`, `document_id`, `modality`, `date_from`, `date_to`). Both models use `extra="forbid"`. Before this, 1-B's body was silently accepted and their filters ignored, so they got unfiltered results with no error (the red tests showed it). `SearchResponse.total` became `total_count` (= results returned).
  - **Public app:** `src/rag/api/public_app.py` mounts only search and `/health`, with no docs or openapi. It reuses `app.lifespan` and `app.health_check`. A quick tunnel cannot filter paths, so the tunnel points at this app on 127.0.0.1:8100, never at :8000.
  - **Keys:** the public process gets its own `API_KEYS` env holding only 1-B's key.
- **Files:** `src/rag/models/api.py`, `src/rag/api/search.py`, `src/rag/api/public_app.py` (new), `tests/api/test_public_app.py` (new, 13), `tests/api/test_search.py` (+7, nested shape), `tests/properties/test_search_props.py`, `scripts/smoke_e2e.py`, `tests/search_accuracy/run_search_accuracy.py`, `static/visualiser/cards_features.js`. Answer sheet: `docs/TEAM_1B_SEARCH_API.md`.
- **Tests (evidence):**
  - [x] 9 search tests red first (filters ignored, flat shape accepted, `total`).
  - [x] Full suite **218 passed** (198 before).
  - [ ] Live: cloudflared plus :8100 through the tunnel URL, and a latency run. Blocked: the Docker daemon is unresponsive (`docker ps` hangs, Qdrant :6333 does not answer).
  - [ ] `smoke_e2e.py` against the main API.
- **Rollback:** stop cloudflared and the :8100 uvicorn, which ends public exposure. `git revert` restores the flat filters and `total`; delete `public_app.py` and its test. No schema, data or collection change.

## FEAT-014: Real source connectors: Slack, IMAP email, a folder of files  [done, Slack verified live against the simulation]
- **Goal:** ingest real Slack / mailbox / wiki-export content, not only the simulation bridge.
- **Approach:** `src/rag/connectors/{slack,email_imap,files}.py` turn each source into `DocumentSubmissionRequest`s; `scripts/sync_sources.py --slack --email --files <dir> --since-days N` POSTs them to the ingestion API, so auth, validation and content-hash dedup apply and a re-run is idempotent (unchanged items come back `duplicate`). Slack: one document per thread (transcript lines `[time UTC] Name: text`, mentions/links resolved), images downloaded with the bot token (sent only to Slack hosts) and passed inline as data: URIs for OCR; 429/5xx/garbled JSON retried 1/2/4 s (`retry_with_backoff`). Email: IMAP folder opened read-only, `BODY.PEEK` (never marks mail read), plain body preferred, image parts inline. Credentials in settings: `SLACK_BOT_TOKEN`, `SLACK_CHANNELS`, `IMAP_HOST/USER/PASSWORD/FOLDER`.
- **Evidence:** `tests/connectors/test_connectors.py` 9 passed (Slack Web API and IMAP fakes). Live: simulation Slack API (with chaos on, 6 injected failures) -> 5 thread documents completed, 3 images OCR'd; second run 5/5 `duplicate`. IMAP not run live (no mailbox credentials).
- **Rollback:** delete `src/rag/connectors/`, `scripts/sync_sources.py`, the settings block.

## FEAT-015: One-command public search for team 1-B (`scripts/serve_public.py`)  [done, verified live]
- **Goal:** turn the tunnel on instantly when needed, with a key only team 1-B holds.
- **Approach:** the script loads or generates the team key (`.secrets/team1b.key`, git-ignored; `--rotate` for a new one), starts `public_app` on 127.0.0.1:8100 with only that key, starts `cloudflared` (quick tunnel, or a named tunnel when `CLOUDFLARE_TUNNEL_TOKEN` + `PUBLIC_URL` are set), waits until the public URL answers, self-checks it (health, key, no key, dev key refused, ingestion/visualizer/docs 404) and prints `SEARCH_API_URL`. Ctrl+C stops both. Also: constant-time key compare (`auth.py`), 64 KB body cap on the public app.
- **Evidence:** live 7/7 self-check through `*.trycloudflare.com`; 30 team-1-B-shaped queries p50 233 ms / p95 312 ms. **Rollback:** delete the script; stop it to end all exposure.

## FEAT-016: Scheduled Slack + email sync every 12 hours  [done, tests green; schedule verified in the worker]
- **Goal:** new Slack messages and emails reach the pipeline without anyone running the sync by hand. The user chose a 12-hour delay over a real-time listener.
- **Approach:** the fetch/submit logic moved from `scripts/sync_sources.py` into `src/rag/connectors/sync.py` (`configured_sources`, `fetch`, `submit`, `sync`). The script stays as a thin CLI for an immediate sync. Celery beat entry `sync-sources` runs task `src.rag.workers.tasks.sync_sources` every `SOURCE_SYNC_INTERVAL_HOURS` (12) on `low_priority`; it POSTs to `SOURCE_SYNC_API_URL` with `API_KEYS[0]`, so auth and content-hash dedup apply. Each run re-reads `SOURCE_SYNC_SINCE_DAYS` (7). A source without credentials is skipped, and one failing source is logged and reported without stopping the others. Docker: the worker runs `-B` (embedded beat; only one worker may) and gets `SLACK_*` / `IMAP_*` from the host `.env` through compose interpolation.
- **Files:** `src/rag/connectors/sync.py`, `src/rag/workers/{celery_app,tasks}.py`, `src/rag/config/settings.py`, `scripts/sync_sources.py`, `docker-compose.yml` (user approved), `tests/connectors/test_sync.py`, `tests/celery/test_celery_queues.py`.
- **Evidence:** 4 new tests red first, then green; full suite run after the change (see HANDOVER).
- **Known limit:** a reply to a Slack thread whose first message is older than `SOURCE_SYNC_SINCE_DAYS` is not picked up (connector reads channel history from that date). First scheduled run happens one interval after the worker starts; run the script for an immediate sync.
- **Rollback:** `git revert` the commit; `docker compose up -d --build celery-worker`. No schema or data change.

## FEAT-017: Connect tab + Slack OAuth (checklist steps 1 and 2)  [done; Slack sync verified live, OAuth click not run]
- **Goal:** connect sources from the dashboard instead of `.env` edits and scripts.
- **Approach:** `connections` table (migration `0004`, one row per provider: token, single-use OAuth state, last sync), written only by `services/connection_service.py`. `GET /api/v1/connections` (API key) returns one `ConnectionStatus` per slack / gmail / jira / notion, never the token; `.env` credentials count as connected (`via: "env"`). Dashboard: "Connect sources" button switches to four cards (`static/visualiser/connect.js`), green when connected, with the last sync. Slack: `GET /connect/slack` (internal app) redirects to Slack's OAuth v2 with a fresh state and `slack.BOT_SCOPES`; `GET /connect/slack/callback` (internal app and `public_app`, because Slack needs the https tunnel URL) checks the state (single use, 10 min), exchanges the code (`slack.exchange_code`), stores the bot token and queues `sync_sources` at once. `connectors/sync.py` and the beat task use the stored token, falling back to `SLACK_BOT_TOKEN`, and record each run per card. The Slack connector now joins public channels it is not in (`channels:join`).
- **Evidence:** pytest 258 passed (16 new: `tests/api/test_connections_api.py`, `tests/connectors`); smoke 42/42; live with the real workspace: migration up/down/up on Postgres; the card shows Connected (.env); the `sync_sources` task joined 4 public channels (7/7 member), queued the workspace's 2 messages, both completed, top search hit 0.991; last sync recorded on the card; `/connect/slack` without an app answers 503 naming the missing settings. Not run: the OAuth click (needs `SLACK_CLIENT_ID/SECRET` + a tunnel redirect URL).
- **Rollback:** `alembic downgrade 0003_webhook_secret`, `git revert`.

## FEAT-018: Notion connector + Connect Notion (checklist step 3)  [done; OAuth and a real workspace not run: no Notion app yet]
- **Goal:** pages from Notion become searchable wiki documents, connected with one click.
- **Approach:** `connectors/notion.py`: Notion API 2022-06-28, `search` for pages newest-edited first (stops at the look-back window), block children rendered as markdown (headings, lists, to-dos, code, quotes, tables; nested blocks 3 deep), trashed pages skipped, image captions kept but external image URLs never fetched; 429/5xx/garbled JSON retried. One wiki document per page (`source_document_id` = page id, timestamp = last edit, metadata url). OAuth: `authorize_url` (`owner=user`) and `exchange_code` (Basic auth). The OAuth routes are now generic, `/connect/{provider}` and `/connect/{provider}/callback`, over `{PROVIDER}_CLIENT_ID/SECRET/REDIRECT_URI`, so Slack and Notion share the state check, token storage and first sync. The first sync after connecting reads `SOURCE_FIRST_SYNC_DAYS` (365) of history; the 12-hour schedule keeps `SOURCE_SYNC_SINCE_DAYS` (7). `sync.py` syncs Notion when a token is stored; `scripts/sync_sources.py --notion`.
- **Evidence:** pytest 272 passed (14 new, red first: `tests/connectors/test_notion.py` against a fake of the Notion API, Notion install/callback/cross-provider state in `tests/api/test_connections_api.py`, Notion sync in `test_sync.py`, first-sync window in `test_celery_queues.py`). Live: `/connect/notion` 503 naming the missing settings, `/connect/jira` 404, forged callback 400, the real Slack workspace re-synced through the generic path with the 365-day window (2/2 duplicate), Notion card shows Connect Notion, no console errors.
- **Not run:** a real Notion install (needs `NOTION_CLIENT_ID` / `NOTION_CLIENT_SECRET` from a public integration). **Rollback:** `git revert`; no schema change.

## FEAT-019: Jira connector + Connect Jira with token refresh (checklist step 4)  [done; a real Jira site not run: no Atlassian app yet]
- **Goal:** Jira issues and their comments become searchable ticket documents, connected with one click.
- **Approach:** `connectors/jira.py`: Atlassian OAuth 2.0 (3LO) with `read:jira-work read:jira-user offline_access`; `exchange_code` names the granted site(s) as the account; `accessible-resources` finds every Jira site; the enhanced JQL search (`/rest/api/3/search/jql`, `nextPageToken`) reads `updated >= -Nd` newest first; descriptions and comments (Atlassian Document Format) flattened to text lines; one ticketing document per issue: id = issue key, title `KEY: summary`, author = reporter, timestamp = created, metadata status / priority / type / assignee / labels / url. Access tokens last an hour: `sync._live_jira_token` refreshes one that expires within 2 minutes and stores the rotated refresh token at once; a revoked install shows as an error on the Jira card while the other sources still sync. New typed `OAuthGrant` (token, account, refresh token, expiry) returned by every connector's `exchange_code`; `connections.refresh_token/expires_at` now used.
- **Evidence:** pytest 280 passed (8 new, red first: `tests/connectors/test_jira.py` against a fake of the Atlassian APIs, Jira install in `test_connections_api.py`, refresh + revoked install in `test_sync.py`). Live: `/connect/jira` 503 naming the missing settings, `/connect/gmail` 404, forged Jira callback 400, the real Slack workspace still syncs, Jira card shows Connect Jira, no console errors.
- **Not run:** a real Atlassian site (needs `JIRA_CLIENT_ID` / `JIRA_CLIENT_SECRET`). **Rollback:** `git revert`; no schema change (the columns came with 0004).

## FEAT-020: Connect Gmail (Google OAuth, Gmail API) replacing the IMAP password (checklist step 5)  [done; a real Google account not run: no OAuth client yet]
- **Goal:** connect the company Gmail inbox with one click instead of an IMAP app password, keeping the email document shape.
- **Approach:** `connectors/gmail.py`: Google OAuth with `gmail.readonly` only, `access_type=offline` + `prompt=consent` (a refresh token every time), account = the mailbox address from the Gmail profile; `messages.list` with `newer_than:Nd` (spam and trash excluded), each message fetched `format=raw` and parsed by `email_imap.message_to_document`, so Gmail and IMAP emails are identical documents; at most 500 messages per run (`MAX_MESSAGES`). The sync's email source uses a connected Gmail first and IMAP only without one (other mail providers). Token refresh is shared with Jira: `sync._live_token(provider, connector)`. Shared connector helpers in `connectors/__init__.py`: `request_json` (retries, 429 Retry-After, 5xx, garbled JSON, the source's own error message) and `token_grant` (OAuth token endpoint -> `OAuthGrant`); Notion and Jira moved onto them, removing their copies.
- **Evidence:** pytest 288 passed (8 new, red first: `tests/connectors/test_gmail.py` against a fake of Google's OAuth and Gmail APIs, Gmail-over-IMAP + refresh in `test_sync.py`, Gmail install in `test_connections_api.py`); the Notion and Jira tests stayed green through the helper move. Live: all four `/connect/{provider}` routes name their missing settings, forged Gmail callback 400, unknown source 404, real Slack still syncs. Checklist final check (`fake_data/kathica/test_questions.json`, expected source in the top 5): 22/23 week-1 questions answerable from the loaded tickets / emails / wiki (MRR 0.891); Slack-only questions 2/7 because only 2 of the scripted Slack posts exist yet; week-2 questions need week 2 posted.
- **Not run:** a real Google account (needs `GMAIL_CLIENT_ID` / `GMAIL_CLIENT_SECRET`). **Rollback:** `git revert`; no schema change.

## FEAT-021: One onboarding link per manager, each connects their own Slack, Notion, Gmail and Jira  [done; real consent screens not run: no OAuth apps yet]
- **Goal (user's words, condensed):** 50 managers each get one link; the page is a checklist of the four apps; the manager clicks each, allows it on the app's own permission page, comes back, and is done after four. Replaces the company-wide Connect tab and its per-source redirect-URL settings.
- **Approach:** `managers` table (random 32-char id = the link secret) and `connections` keyed by (manager, provider) (migration `0005`). Admin API `POST/GET/DELETE /api/v1/managers` (API key) and a "Managers" dashboard tab (paste names, copy links, see each manager's 4 steps). Manager routes (`onboard_router`, also on `public_app` for the tunnel): `/onboard/{id}` checklist page, `/onboard/{id}/connect/{provider}`, `/connect/{provider}/callback` -> back to the page. Redirect URLs come from one `PUBLIC_BASE_URL` instead of four `*_REDIRECT_URI`s. The sync walks every manager's apps (first sync after a connect covers only that manager's app), records results per manager, and reads a Slack bot token shared by several managers once. `serve_public.py` runs `public_app` with proxy headers so tunnel requests build https URLs.
- **Evidence:** pytest 292 passed, with 22 onboarding tests (`tests/api/test_connections_api.py`) and 8 sync tests (`tests/connectors/test_sync.py`); migration up/down/up on live Postgres; live on :8010: link created, page renders 0/4, Connect redirects to the real consent URLs with the right redirect URI, forged callback 400, admin API not on `public_app`.
- **Not run:** real consent screens (needs the four OAuth apps). **Rollback:** `alembic downgrade 0004_connections` (drops managers and their tokens), then `git revert`.
