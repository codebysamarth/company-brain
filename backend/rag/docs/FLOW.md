# Execution flow

## Ingest: `POST /api/v1/documents`
Entry: `src/rag/api/ingestion.py::submit_document`
1. `verify_api_key` (`api/auth.py`). `PayloadSizeLimitMiddleware` (plain ASGI) rejects bodies over 50MB with 413: by `Content-Length` up front, and by bytes received for chunked uploads.
2. `TransformationService.content_hash(request.content)`: SHA-256 of the cleaned submitted text (not the extractor output, which prefixes titles).
3. `document_service.register_document`:
   - hash already stored (any source type, or same id unchanged) -> **200** `{status: "duplicate", document_id, duplicate_of}`, nothing queued. Exception: a FAILED doc re-sent under its own id is retried.
   - else upsert `DocumentRecord` keyed by `(source_type, source_document_id)` with the hash (it does not touch status). A concurrent identical submit loses on the unique index (`IntegrityError`) and gets the 200 duplicate.
   - a non-duplicate also emits `document.created` (new row) or `document.updated` (`webhook_service.emit`, status `queued`).
4. `TaskService.create_task` creates the `TaskRecord` and sets task + document to `queued` in one commit.
5. `process_document_pipeline.apply_async(kwargs={task_id, raw_payload}, queue=high_priority|default)`, then return 202 `{task_id, status_url}`.

Worker: `src/rag/workers/tasks.py::process_document_pipeline(task_id, raw_payload)`. It is a Celery adapter that uses one `session_scope` per run. Every stage goes through `TaskService.update_stage`, which sets `tasks.stage` and `documents.status` together and commits:
`EXTRACTING` + `SourceExtractor.extract` -> `services/indexing.py::index_document(db, store, task_id, text, metadata)`:
`TRANSFORMING` `normalize_document` (body + `sections` + image refs from markdown/HTML merged with `metadata.images`) + `image_analysis.analyze` (OCR text per image; allowlisted fetch, failures skipped) -> `CHUNKING` `ParentChildChunker.chunk_document` (parents `{documents.id}_chunk_n`, children `{parent}_c{j}` with the contextual header) + replace `ChunkDBRecord`s with the parents, doc title/chunk_count (= parents), commit -> `EMBEDDING` `embed_children` -> `INDEXING` `init_collection` + `upsert_document_embeddings` (old points deleted first; each point gets `dense` + `bm25` vectors) + `_confirm_indexed` (Qdrant's point count for the doc must equal the embeddings written, Req 6.5) -> `COMPLETED`. A child that fails to embed gets no point (Req 5.4, BUG-010).
Then `indexing.completed` is emitted (`_notify`: a webhook failure is logged and never fails the task).
Failure, transient (retries left): `update_stage(QUEUED, error=reason)` (task and document back to `queued`, reason in `tasks.error` and the history), then `self.retry` with backoff `5 * 2**n` s, at most 3 retries. Failure, permanent (the last retry, or a `ValueError`: unknown source type or pydantic schema validation, Req 2.4, never retried): `TaskService.mark_failed` (task and document FAILED, so a re-send retries) and `indexing.failed`.
Poll: `GET /api/v1/tasks/{id}` -> `TaskService.get_task_status` (includes `document_id`); `status` is `TaskStage.status` (queued | processing | completed | failed), `stage` is the step. `GET /api/v1/documents/{document_id}` -> document status and chunk_count, 404 if missing.

## Delete: `DELETE /api/v1/documents/{source_type}/{source_document_id}`
Entry: `src/rag/api/ingestion.py::remove_document`
1. `verify_api_key`. `SourceType` path enum (422). `document_service.find_document` -> 404 if missing.
2. `document_service.delete_document`: 409 if `doc.status` is an in-progress stage (`extracting` through `indexing`; status follows the task on every transition). Otherwise `QdrantVectorStore.count_document_points` + `delete_documents([doc.id])` **first**, then `db.delete(doc)` + commit (chunks and tasks cascade).
3. Qdrant `ApiException` -> 503 + `Retry-After: 30`, and the Postgres row is untouched. Success -> `document.deleted` emitted (last status), 200 `{status: "deleted", document_id, source, chunks_deleted, points_deleted}`.

## Webhooks (Req 8)
Register: `POST /api/v1/webhooks` (`api/webhooks.py`, API key) `{url, event_types[], secret}` -> 201; `GET` lists, `DELETE /{id}` -> 204/404.
Emit: `webhook_service.emit(db, event_type, document_id, status, task_id)` -> one `WebhookDeliveryLog` row (attempts 0) per healthy subscriber of that event -> `celery_app.send_task("...deliver_webhook", queue="low_priority")` (by name: no import cycle).
Deliver: `tasks.deliver_webhook(delivery_id, body)` -> `webhook_service.attempt_delivery`: `httpx.post` with `X-Webhook-Signature` (hex HMAC-SHA256 of the exact body with the subscriber's secret) and `X-Event-Type`. Non-2xx or error -> retry in 1, 2, 4, 8, 16 s; after the 6th failed attempt the subscriber is marked `is_healthy = false` and gets no more events.
Batch: `SourceExtractor.extract_batch(payloads)` logs one `batch.completed` event with total/succeeded/failed (Req 1.5).

## Scheduled source sync (Slack + email, every 12 hours)
Celery beat (`worker -B` in Docker) -> `sync-sources` every `SOURCE_SYNC_INTERVAL_HOURS` -> `tasks.sync_sources` (`low_priority`) -> `connectors/sync.sync(SOURCE_SYNC_API_URL, API_KEYS[0], SOURCE_SYNC_SINCE_DAYS)`: for each source in `configured_sources()` (credentials set), `fetch` (Slack: one document per thread with activity in the window; IMAP: one per message, read-only) -> `submit` = `POST /api/v1/documents` per document, so the normal request path runs (`duplicate` for unchanged items, `queued` otherwise). A failing source is logged and reported as `{"error": ...}`; the others continue. `scripts/sync_sources.py` runs the same `fetch`/`submit` on demand (plus `--files`).

## Sync sweep (manual deletes in psql/pgAdmin)
`workers/tasks.py::sync_stores_on_start` (Celery `worker_ready`; creates the configured collection first, so a new collection never 404s deletes) and `scripts/sweep_orphans.py` -> `document_service.sweep_orphans`:
Qdrant `document_ids()` minus Postgres row ids -> delete those points. A legacy source-id key with exactly one owner row that has no UUID points is re-keyed instead; a key shared by several rows is reported as `ambiguous` and left alone. It reports completed rows with no points as `missing_vectors`. Idempotent; it returns a `SweepReport`.

## Embedding-model migration (manual, API and worker stopped)
`scripts/reembed_collection.py [old collection]` -> `indexing.reembed_all(db, source=old, target=settings collection)`: for each `completed`/`failed` row, `TaskService.create_task` -> `reembed_document` (`EMBEDDING`: `source.document_records` must be non-empty for a row with chunks -> `EmbeddingService.reembed` of each point's `embedded_text`; `INDEXING`: `target.upsert_document_embeddings`, then target count must equal the source's point count; `COMPLETED`). Both collections must have the hybrid child layout; a flat-layout collection cannot be re-embedded into it (re-ingest instead). Any exception -> `mark_failed`, listed in `ReembedReport.failed`. Queued/in-progress rows are skipped. Finally it checks target points == expected and `count_points_from_other_models == 0`. Exit 1 otherwise. Never writes the source.

## Search: `POST /api/v1/search`
Entry: `src/rag/api/search.py::search` -> `services/retrieval.search` (the visualizer's `/visualize/search` calls the same function, without filters). The same router is mounted by `api/public_app.py` (127.0.0.1:8100, search + `/health` only), which is what the Cloudflare quick tunnel exposes to team 1-B: `internet -> trycloudflare.com -> cloudflared -> :8100`.
1. `verify_api_key`. `SearchRequest` validation (`extra="forbid"`, so an unknown field or filter is a 422): non-empty query, `context` ≤4000 chars (accepted, not used for ranking), `top_k` 1..100, `filters` (`SearchFilters`: enum `source_type`, `document_id`, enum `modality`, `date_from`/`date_to`). `filters.model_dump(exclude_none=True)` goes to retrieval. The response is `{results, total_count}`.
2. `EmbeddingService().embed_query(query)`: prepends the model's query instruction (bge: `"Represent this sentence for searching relevant passages: "`), then embeds. Chunks are never prefixed.
3. `QdrantVectorStore.search_hybrid(query, vector, limit=max(top_k, HYBRID_CANDIDATES))`: `_build_filter` once, then `query_points` on `dense` and on `bm25` (`bm25_query_vector`; skipped when the query has no terms) -> `_fuse` (RRF k=60) -> `RetrievalCandidate`s (child `embedded_text`, `parent_chunk_id`, a `SearchResultItem` carrying the parent text).
4. `Reranker.scores` on the first `RERANK_CANDIDATES` candidates' `embedded_text` (sigmoid, 0-1), sorted; the rest follow in fusion order with score 0.0. `_best_per_parent` keeps each parent once at its best child's rank, up to `top_k`. `relevance_score` is the reranker probability, not cosine. Both models are cached module-wide (`embedding.load_model`) and pre-warmed by `app.py`, which also creates the collection.
5. `qdrant_client ApiException` -> 503 + `Retry-After: 30`.

## Dashboard (no auth)
`/` serves `static/pipeline_visualisation.html` + `static/visualiser/*.js` (14 cards; reads stored points with their `dense` + `bm25` vectors straight from Qdrant :6333). Cards 1-8 call `/api/v1/visualize/{process,qdrant-status,db-tables}` (`api/visualizer.py`), which run the stages synchronously. Cards 9-14 use the real API with the key from the header: `POST /documents` + task polling (live, outage), `POST /search`, refusals (guardrails), `POST/DELETE /webhooks` with `/visualize/webhook-sink` as the subscriber, `DELETE /documents/...`.
`/visualize/process`: when `store_in_qdrant`, `register_document` + `TaskService.create_task`, then the worker's `index_document` (same write order, keying and stage tracking). A duplicate gives `qdrant.status = "duplicate"` and nothing is written. A failed index gives `TaskService.mark_failed` and `qdrant.error`. Every path that stores nothing (preview-only, duplicate, failure) renders `indexing.preview_document`, which writes nothing.

## Manager onboarding (`api/connect.py`)
Admin: dashboard "Managers" -> `POST /api/v1/managers {name, email}` (API key) -> `connection_service.create_manager` (random id = the link secret) -> link `{PUBLIC_BASE_URL}/onboard/{id}`; `GET /api/v1/managers` shows each manager's four steps; `DELETE /api/v1/managers/{id}` drops the link and that manager's tokens.
Manager: `GET /onboard/{id}` (internal app and `public_app`, no API key) -> checklist page Slack, Notion, Gmail, Jira -> "Connect X" -> `GET /onboard/{id}/connect/{provider}` -> `begin_install` (state on the `(manager, provider)` row) -> 307 to the app's consent page with redirect `{PUBLIC_BASE_URL}/connect/{provider}/callback` -> Allow -> `oauth_callback`: `consume_state` (single use, 10 min, per provider) gives the manager -> `<connector>.exchange_code` -> `save_token` on that manager's row -> `send_task("...sync_sources", since_days=SOURCE_FIRST_SYNC_DAYS, manager_id, provider)` -> 303 back to `/onboard/{id}?connected=<provider>`. Denied or failed: 303 back with `failed=<provider>&reason=...`; forged or expired state: 400 page.
`sync_sources` (beat every 12 h over 7 days, or right after a manager connects one app over 365, for that app only) -> `connectors/sync.sync`: `connection_service.connected()` (every manager's connected apps) -> `_live_token` (Jira and Gmail refreshed when expiring within 2 minutes, new pair stored first) -> `slack` / `notion` / `gmail` / `jira` `.fetch_documents` -> `POST /api/v1/documents` -> `record_sync` on that manager's row. A token several managers share (one Slack workspace's bot) is read once per run. Then the company `.env` sources: `SLACK_BOT_TOKEN`, IMAP.

## Offline retrieval experiments (`experiments/`, no live services)
Parity replay of the deployed path: `python -m experiments.p_production.run` -> `indexing.preview_document` per corpus doc into a local `QdrantVectorStore` -> `retrieval.search` per question (ACL applied after retrieval) -> harness metrics -> `experiments/p_production/replay_<date>.json`.

`python -m experiments.<exp>.run` -> `harness.run.run_one(config)` per `Config`:
1. `harness.corpus.load_corpus`: `dataset.corpus_v1.documents()` (30 labelled + 415 frozen distractors) -> `SourceExtractor.extract` -> `indexing._normalize` (the worker's stages), plus structure sections (heading paragraphs / email `From:` headers, cleaned by `clean_markdown`).
2. `harness.units`: `prod` (worker `TokenChunker` as deployed), `flat` (same chunker on the embedding model's tokenizer) or `parent_child` (sections -> 512-cl100k parents -> small children, optional `title > heading | source | date` header).
3. `EmbeddingService(model).embed_texts` -> `harness.index.Index`: fresh Qdrant local collection at `experiments/_indexes/<config>` (+ in-process BM25), payload `acl` / `source_type`.
4. Per question: `Pipeline.retrieve` = `embed_query` -> dense (ACL + source filter) [+ BM25 -> RRF] -> production `Reranker` on the head [10] -> top 20 [-> parent dedup] -> `build_context` (2000 / 1000 cl100k) -> `metrics.score_question` (quote-based gold).
5. Result JSON in `<exp>/results/`. `python -m experiments.compare` -> bootstrap vs B0, gate check, `experiments/summary.md`. Results are logged in `docs/EXPERIMENTS.md`.

