# Constraints: what must not be touched or broken

## Never, unless the user explicitly asks
- `.env`, infra configs (`docker-compose.yml`, `Dockerfile`, `alembic.ini`), deployment pipelines. (Exception granted 2026-10-18: Qdrant healthcheck in `docker-compose.yml` only. Granted 2026-10-27: CPU torch, OCR libs and model warm-up in `Dockerfile`; `migrate` service, `hf_cache` volume and `extra_hosts` in `docker-compose.yml`.)
- Global installs. Use `.venv` only.
- `.agents/skills/ppt-master/`, `skills/`: unrelated tooling.
- `simulation/` internals while working on `src/rag/`. Only keep its bridge output in step with `DocumentSubmissionRequest`.

## Invariants that break silently
- `_VECTOR_SIZE = 384` (`vector_store.py`) is tied to `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`. Changing the model means a **new** `QDRANT_COLLECTION_NAME` too (same-size vectors from two models mix silently), then `scripts/reembed_collection.py <old collection>`. Every point carries `embedding_model`.
- Image URLs are submitter-controlled: fetch them only through `services/image_analysis` (host allowlist `IMAGE_FETCH_ALLOWED_HOSTS`, no redirects, `image/*`, `IMAGE_MAX_BYTES`). Never add a second fetch path, and never put a `data:` URI into chunk text. An image failure skips the image, never the document.
- Every chunk text, image chunks included, goes through `TokenChunker.windows`, so no parent passes `CHUNK_SIZE` and no child the model window. Window overlap is whole trailing sentences within `chunk_overlap` (0 = none, BUG-016).
- `TaskRecord.status_history` must be reassigned, never mutated in place (SQLAlchemy won't see it).
- `tasks.stage` and `documents.status` are written only by `TaskService` (`create_task`, `update_stage`, `mark_failed`), together, in one commit. The delete guard, the dedup retry rule and the sweep read `documents.status`; a status written anywhere else is how BUG-007 happened. Every task belongs to an existing document row.
- Worker failure semantics (BUG-012): a transient error with retries left puts the task and document back to `queued` with the reason in `tasks.error`; only the last retry or a `ValueError` (`tasks._INVALID_INPUT`: invalid input, never retried) marks them `failed` and emits `indexing.failed`. Raise `ValueError` only for input that will never succeed.
- `EmbeddingService.embed_texts` may return fewer vectors than texts (skipped chunks, Req 5.4). Never zip it with its inputs; use `_embed_by_position` (BUG-010).
- `embedding.load_model` skips `_MODEL_CACHE` when the model class is mocked. Tests rely on this.
- Queries are embedded only via `EmbeddingService.embed_query` (adds the model's query instruction); chunks never get it. Embedding a query with `embed_texts` silently costs ~2 top-1 questions on the eval. A new embedding model needs its own entry in `_QUERY_INSTRUCTIONS` (or none).
- `relevance_score` from search is the reranker's 0-1 sigmoid score, not cosine. Do not filter on it: correct answers have scored as low as 0.0005, while the out-of-corpus best is 0.0002 (docs/ACCURACY.md).
- Re-ingestion idempotency: delete old chunks and vectors by `document_id` before inserting. Point IDs are `uuid5(chunk_id)`.
- **Chunk rows are parents, Qdrant points are children** (experiment D, 2026-10-22). `documents.chunk_count` = parents; points per document >= chunk_count. Child ids are `{parent chunk_id}_c{j}`, and `vector_store._candidate` recovers the parent from that suffix, so never add `_c` to parent ids. Every point has a `dense` and a `bm25` named vector; a collection with another layout needs a new `QDRANT_COLLECTION_NAME` and a re-ingest (it cannot be re-embedded: Postgres keeps only the content hash).
- `_BM25_AVG_TERMS` (vector_store.py) and the header format (`chunking._header`) are part of the indexed data: changing either means a new collection and a re-ingest.
- Webhook delivery never fails or delays ingestion: `emit` only writes log rows and enqueues `deliver_webhook` on `low_priority`; the worker wraps it in `_notify`. `webhook_subscribers.secret` is stored in plaintext on purpose (HMAC signing needs it): never return it from an endpoint or log it.
- Chunk rows and Qdrant points are written only by `services/indexing.index_document`, which chunks under the Postgres UUID. A second copy of the pipeline is how BUG-006 happened (chunk ids built from the source id collide across source types).
- `documents.raw_content_hash` is unique and means `TransformationService.content_hash(submitted content)`. Every writer (API, worker, visualizer) uses that function, never `NormalizedDocument.raw_content_hash` (extractor output, title-prefixed). Document rows are created only via `services/document_service.register_document`.
- Every Qdrant point's `document_id` payload is the Postgres `documents.id` UUID (API, worker and visualizer). Anything else is an orphan to the sweep and will be deleted.
- Document deletes go through `document_service.delete_document` (Qdrant first, then Postgres). After a manual SQL delete, run `scripts/sweep_orphans.py` (the worker also runs it on start).
- Dashboard HTML exists once: `static/pipeline_visualisation.html` (CSS + shell); its scripts are `static/visualiser/*.js`, loaded from `/static`, so open it through the API. `static/live_pipeline.js` is unused.
- All shared types live in `src/rag/models/`. No type fragmentation across components.
- `/api/v1/visualize/*` is unauthenticated by design (demo dashboard). Do not copy that pattern to real endpoints.
- `connections.access_token` is a manager's live app token in plaintext (the sync needs it): never return it from an endpoint or log it. Only `connection_service` reads or writes `managers` and `connections`.
- A manager's id is the secret in their onboarding link (`/onboard/{id}`): never log it in full or show it outside the admin API. `public_app` serves only `onboard_router` (the manager page, starting an install, the OAuth callback); never mount the admin `/api/v1/managers` routes there.
- Never fetch a URL found inside source content from the sync (Notion external images, links): page authors choose them (SSRF). Images reach OCR only as data: URIs downloaded from the source's own authenticated API, or through `image_analysis`'s allowlist.
- The Cloudflare tunnel targets only `src/rag/api/public_app.py` (127.0.0.1:8100), never :8000: a quick tunnel cannot filter paths, so whatever that app mounts is public. Add a router there only on purpose. Its process runs with its own `API_KEYS` (team 1-B's key only).
- The search request and response shape (`SearchRequest`, `SearchFilters`, `SearchResponse`) is team 1-B's client contract: `{query, context, top_k, filters}` -> `{results, total_count}`. Any change must be agreed with them first.
- Tests must not need live services: SQLite in-memory plus `QdrantClient(":memory:")`.
- `experiments/` is offline only: it never writes to the live Postgres, Qdrant server or `simulation.db`. Each config gets its own Qdrant local index under `experiments/_indexes/` (git-ignored). It reuses `src/rag` stages and must not grow a second copy of them.
- `experiments/dataset/*_v1*` (corpus, distractors, questions, gold) is frozen: any edit changes the dataset hash and makes old results incomparable (`compare.py` refuses mixed hashes). Make a `_v2`.
- Experiment gates in `docs/EXPERIMENTS.md` are pre-registered. Do not change them after seeing results; state a new criterion for the next round instead.

