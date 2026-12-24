# Enterprise RAG Data Ingestion Pipeline (Service 1A)
## Current Implementation Status & Requirements Audit Matrix

> **Audit Date**: October 27, 2026 (re-audited against the code, not the previous table)  
> **Current Milestone**: **Sprint 6 / Checkpoint B Complete** (Semantic Search API, HMAC Webhook Engine, hybrid parent/child retrieval)  
> **Next Milestone**: Sprint 7-8 hardening (experiment F freshness ranking, BUG-010, full Docker Compose run)  
> **Overall Architecture Progress**: **56/56 criteria implemented** (198/198 tests passing incl. 17 property tests for Properties 1-27; live smoke 42/42). The 2026-10-27 re-audit found claims that did not match the code (1.4, 3.4, 5.4, 6.5, 9.5, 11.4, 11.5); fixed as BUG-010 and BUG-012 to BUG-015, or reworded (`docs/BUGS.md`).

---

## Executive Summary

| Requirement Category | Total Criteria | Implemented | Pending / In-Progress | Status |
| :--- | :---: | :---: | :---: | :--- |
| **Req 1: Data Extraction from Sources** | 5 | 5 | 0 | 🟢 100% Complete |
| **Req 2: Data Transformation & Normalization** | 4 | 4 | 0 | 🟢 100% Complete |
| **Req 3: Asynchronous Task Processing** | 5 | 5 | 0 | 🟢 100% Complete |
| **Req 4: Document Chunking** | 5 | 5 | 0 | 🟢 100% Complete |
| **Req 5: Embedding Generation** | 5 | 5 | 0 | 🟢 100% Complete |
| **Req 6: Vector DB Storage & Indexing** | 5 | 5 | 0 | 🟢 100% Complete |
| **Req 7: Unified Semantic Search API** | 6 | 6 | 0 | 🟢 100% Complete |
| **Req 8: Webhook Notifications** | 6 | 6 | 0 | 🟢 100% Complete |
| **Req 9: Data Loading & Persistence** | 5 | 5 | 0 | 🟢 100% Complete |
| **Req 10: Multi-Modal Data Support** | 4 | 4 | 0 | 🟢 100% Complete (Foundation) |
| **Req 11: Ingestion API** | 6 | 6 | 0 | 🟢 100% Complete |
| **TOTAL** | **56** | **56** | **0** | **100% Completed** |

---

## Detailed Requirement-by-Requirement Breakdown

### Requirement 1: Data Extraction from Corporate Sources
*User Story: As a system operator, I want to ingest data from multiple simulated corporate sources, so that all company knowledge is captured in a unified repository.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **1.1** | Extract raw content and emit structured extraction result | ✅ Implemented | `SourceExtractor.extract(source_type, payload)` returns clean text & `DocumentMetadata` (`src/rag/services/extraction.py`). |
| **1.2** | Support Email, Messaging (Slack/Teams), Ticketing (Jira), and Wiki | ✅ Implemented | Handlers `_extract_email`, `_extract_messaging`, `_extract_ticketing`, `_extract_wiki` operational (`src/rag/services/extraction.py`). |
| **1.3** | Preserve original metadata (source type, author, timestamp, unique ID) | ✅ Implemented | Preserved in strongly-typed Pydantic model `DocumentMetadata` (`src/rag/models/documents.py`). |
| **1.4** | Log failure and retry up to 3 times with exponential backoff if unreachable | ✅ Implemented | Sources push to the API, so extraction never calls a remote source. An extraction failure is logged, its reason recorded in `tasks.error`, and the whole task retried 3x at 5/10/20 s (`workers/tasks.py`). (`retry_with_backoff` in `extraction.py` is tested but not used in the pipeline.) |
| **1.5** | Emit batch completion event with success/failed document counts | ✅ Implemented | `SourceExtractor.extract_batch` returns `BatchExtractionResult` and logs one `batch.completed` event (`BatchCompletionEvent`: total/succeeded/failed) (`src/rag/services/extraction.py`, `tests/services/test_extraction.py`). |

---

### Requirement 2: Data Transformation and Normalization
*User Story: As a system operator, I want extracted data to be normalized into a consistent format, so that downstream processing handles all sources uniformly.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **2.1** | Transform raw content into `NormalizedDocument` schema | ✅ Implemented | `TransformationService.normalize_document` builds standard schema with title, body, metadata, and source ref (`src/rag/services/transformation.py`). |
| **2.2** | Strip HTML tags, markdown syntax, and proprietary markup | ✅ Implemented | `clean_html_content` (BeautifulSoup boilerplate stripping) and `clean_markdown_content` (syntax removal) (`src/rag/services/transformation.py`). |
| **2.3** | Extract text and tag image references with descriptive metadata | ✅ Implemented | Regex parses standard markdown `![alt](url)` and wiki `![[image.png]]`, emitting `ImageReference` objects (`src/rag/services/transformation.py`). |
| **2.4** | Reject invalid documents, log validation errors in Metadata Store | ✅ Implemented | 422 at the API (`DocumentSubmissionRequest`); in the worker a `ValueError` (pydantic `ValidationError`, unknown source) is logged, written to `tasks.error`, and FAILED at once with no retry (BUG-012, `tests/workers/test_tasks.py::test_invalid_document_is_rejected_at_once_without_retrying`). |

---

### Requirement 3: Asynchronous Task Processing
*User Story: As a system operator, I want document processing to execute asynchronously, so that the ingestion API remains responsive during heavy workloads.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **3.1** | Enqueue task to Redis within 500ms and return task ID | ✅ Implemented | `POST /api/v1/documents` dispatches Celery task in `<50ms` and returns `202 Accepted` with `task_id` (`src/rag/api/ingestion.py`). |
| **3.2** | Process tasks in FIFO order within each priority level | ✅ Implemented | 3 dedicated priority queues (`high_priority`, `default`, `low_priority`) configured on Redis broker with `worker_prefetch_multiplier=1` (`src/rag/workers/celery_app.py`). |
| **3.3** | Update task status in Metadata Store at each processing stage | ✅ Implemented | Task state machine updates PostgreSQL `tasks` table across 7 stages: `QUEUED` $\to$ `EXTRACTING` $\to$ `TRANSFORMING` $\to$ `CHUNKING` $\to$ `EMBEDDING` $\to$ `INDEXING` $\to$ `COMPLETED` (`src/rag/workers/tasks.py`). |
| **3.4** | Retry task up to 3 times, record failure reason, mark as failed | ✅ Implemented | `max_retries=3`, backoff `5 * 2**n` s. A failure with retries left is recorded (`tasks.error` + history) and the task is `queued`; only the last retry marks it FAILED (fixed 2026-10-27, BUG-012; verified live by stopping Qdrant mid-ingest). |
| **3.5** | Emit status event to Webhook Service upon completion or permanent failure | ✅ Implemented | Worker emits `indexing.completed` after indexing and `indexing.failed` only when retries are exhausted (`src/rag/workers/tasks.py::_notify`); verified live with a local receiver. |

---

### Requirement 4: Document Chunking
*User Story: As a system operator, I want documents to be split into semantically meaningful chunks, so that search results are precise and contextually relevant.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **4.1** | Split documents into segments with configurable size (512 tokens) and overlap (50 tokens) | ✅ Implemented (deliberate deviation) | `TokenChunker(chunk_size, chunk_overlap)` is configurable (`CHUNK_SIZE=512`, `CHUNK_OVERLAP=50`, tiktoken `cl100k_base`). Production uses it as parent/child: parents 512 with overlap 0, children 128/16 bge tokens (`ParentChildChunker`). Why: `docs/DECISIONS.md` 2026-10-22 and 2026-10-27 (ctx2000 85.3 -> 100). |
| **4.2** | Preserve sentence boundaries (no chunk starts/ends mid-sentence) | ✅ Implemented | Sentence boundary splitting regex with sub-clause punctuation fallbacks (`src/rag/services/chunking.py`). |
| **4.3** | Assign unique chunk ID and associate with parent document ID | ✅ Implemented | Generated deterministic IDs (`{doc_id}_chunk_{index}`) linked to parent `document_id` in PostgreSQL (`ChunkDBRecord`). |
| **4.4** | Attach positional metadata (chunk index, total chunks, character offset) | ✅ Implemented | `ChunkRecord` carries `chunk_index`, `total_chunks`, and `char_offset` (`src/rag/models/documents.py`). |
| **4.5** | Single chunk output if total document tokens $\le$ chunk size | ✅ Implemented | Short-document optimization bypasses window loop and emits a single unified chunk (`src/rag/services/chunking.py`). |

---

### Requirement 5: Embedding Generation
*User Story: As a system operator, I want document chunks to be converted into vector embeddings, so that semantic similarity search is supported.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **5.1** | Generate vector embeddings using configured model | ✅ Implemented | `EmbeddingService` loads `settings.EMBEDDING_MODEL` = `BAAI/bge-small-en-v1.5` (384 dims, 512-token window); 128-token header-prefixed child chunks, so nothing is truncated (`src/rag/services/embedding.py`, FEAT-009). |
| **5.2** | Process chunks in batches of up to 32 chunks per batch | ✅ Implemented | Batch loop encodes slices of up to 32 items (`batch_size=32`) (`src/rag/services/embedding.py`). |
| **5.3** | Associate vector with chunk ID, parent document ID, and source metadata | ✅ Implemented | Encapsulated in `EmbeddingRecord` objects containing vector and complete payload metadata (`src/rag/models/documents.py`). |
| **5.4** | Skip failed chunk and continue processing batch if error occurs | ✅ Implemented | A failed batch falls back to one chunk at a time; a chunk failing alone is logged and skipped, and the others keep their own vectors (`_embed_by_position`; BUG-010 fixed 2026-10-27: before, every later vector shifted onto the wrong chunk). |
| **5.5** | Normalize all generated embedding vectors to unit length ($\|\mathbf{v}\|_2 = 1.0$) | ✅ Implemented | `normalize_embeddings=True` enforced; verified by tests asserting $\sum v_i^2 = 1.0 \pm 10^{-5}$ (`src/rag/services/embedding.py`). |

---

### Requirement 6: Vector Database Storage and Indexing
*User Story: As a system operator, I want embeddings stored in a vector database with proper indexing, so that similarity searches execute efficiently.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **6.1** | Store embedding vectors with metadata in Qdrant collection | ✅ Implemented | Collection `corporate_knowledge_bge_small_hybrid_v1`: named `dense` vector (384, Cosine) + `bm25` sparse vector (IDF) per child chunk, full metadata payload (`src/rag/services/vector_store.py`). |
| **6.2** | Maintain payload indices on `source_type`, `document_id`, and `timestamp` | ✅ Implemented | Payload keyword & integer schema indices configured on collection initialization (`src/rag/services/vector_store.py`). |
| **6.3** | Idempotent replacement: delete existing embeddings on re-ingestion | ✅ Implemented | Filters and purges prior points for `document_id` before inserting new points (`src/rag/services/vector_store.py`). |
| **6.4** | Retry write operations up to 3 times on transient failure | ✅ Implemented | Retry loop with error logging on transient Qdrant write errors (`src/rag/services/vector_store.py`). |
| **6.5** | Confirm successful indexing before marking task as completed | ✅ Implemented | After the upsert (`wait=True`), `indexing._confirm_indexed` checks Qdrant's point count for the document equals the embeddings written; otherwise the task fails/retries and never completes (BUG-014, 2026-10-27). |

---

### Requirement 7: Unified Semantic Search API
*User Story: As a consuming service (Team 1b), I want a unified semantic search endpoint, so that multi-agent orchestration can retrieve relevant company knowledge.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **7.1** | Generate query embedding and perform similarity search | ✅ Implemented | `POST /api/v1/search` -> `services/retrieval.search`: bge query embedding + BM25, hybrid RRF, cross-encoder rerank, one result per parent chunk. Live eval 38/38 top-1 document, MRR 0.980. |
| **7.2** | Return ranked results with chunk text, score, doc ID, and metadata | ✅ Implemented | `SearchResponse` returns `chunk_text`, `relevance_score`, `document_id`, `source_metadata`, `chunk_index`, `total_chunks`, `modality`; ranked by score. |
| **7.3** | Accept optional filters for source type, date range, and document ID | ✅ Implemented | `source_type`, `document_id`, `date_from`/`date_to` filters via `QdrantVectorStore._build_filter` (`tests/test_search.py`). |
| **7.4** | Respect `top_k` parameter (default 10, max 100) | ✅ Implemented | `top_k` default 10, 1..100 enforced by `SearchRequest` (422 otherwise). |
| **7.5** | Respond to search queries within 2 seconds ($<2.0\text{s}$) | 🟢 Verified | Live 2026-10-22 with reranking: p50 313-400 ms, p95 372-511 ms (`scripts/smoke_e2e.py`). |
| **7.6** | Return HTTP 503 with `Retry-After` header if Qdrant is unavailable | ✅ Implemented | `qdrant_client ApiException` -> 503 with `Retry-After: 30`; verified live with `docker stop rag-qdrant` and recovery. |

---

### Requirement 8: Webhook Notifications
*User Story: As a consuming service, I want to receive real-time notifications about document ingestion events, so that dependent systems stay synchronized with the knowledge base.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **8.1** | Dispatch HTTP POST to registered subscribers on status changes | ✅ Implemented | `webhook_service.emit` on document created/updated/deleted and indexing completed/failed -> `deliver_webhook` Celery task (`low_priority`) -> `httpx.post`. |
| **8.2** | Support registration with event type filters | ✅ Implemented | `POST/GET/DELETE /api/v1/webhooks` (`src/rag/api/webhooks.py`); only subscribers of the event type receive it. |
| **8.3** | Include event type, doc ID, timestamp, and status in payload | ✅ Implemented | `WebhookPayload{event_type, document_id, timestamp, processing_status, task_id}`; header `X-Event-Type`. |
| **8.4** | Retry delivery up to 5 times with exponential backoff (10s timeout) | ✅ Implemented | 1 attempt + 5 retries at 1, 2, 4, 8, 16 s, `WEBHOOK_TIMEOUT_SECONDS=10`; each attempt counted in `webhook_delivery_logs`. Verified live (500 then retried 200). |
| **8.5** | Mark subscriber unhealthy and log failure after exhausted retries | ✅ Implemented | After the last retry: delivery log keeps the error, `is_healthy=false`, no further events to that subscriber. |
| **8.6** | Sign outgoing webhook payload with HMAC-SHA256 signature | ✅ Implemented | `X-Webhook-Signature` = hex HMAC-SHA256 of the exact body with the subscriber's secret (`webhook_service.sign`; migration `0003_webhook_secret`). Verified live by an independent receiver. |

---

### Requirement 9: Data Loading and Persistence
*User Story: As a system operator, I want processed document metadata persisted reliably, so that the system maintains a complete record of all ingested content.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **9.1** | Persist document record (source ref, timestamps, chunk count, status) | ✅ Implemented | PostgreSQL `documents` table stores complete metadata (`DocumentRecord` in `src/rag/db/models.py`). |
| **9.2** | Enforce uniqueness on `(source_type, source_document_id)` | ✅ Implemented | `UniqueConstraint("source_type", "source_document_id")` enforced at PostgreSQL schema level (`alembic/versions/0001_initial_schema.py`). Plus content dedup: unique `raw_content_hash` (SHA-256 of cleaned text, any source type) via `alembic/versions/0002_unique_content_hash.py` and `services/document_service.py`; identical text returns 200 `duplicate` (2026-10-18). |
| **9.3** | Re-submission updates existing record and triggers re-processing | ✅ Implemented | `POST /api/v1/documents` updates the existing `DocumentRecord` and enqueues re-indexing when the content changed; unchanged content returns 200 `duplicate` with no task; a FAILED doc re-sent under its id is retried (`src/rag/services/document_service.py`). |
| **9.4** | Referential integrity between documents, chunks, and task records | ✅ Implemented | Foreign keys with `ondelete="CASCADE"` link `chunks.document_id` and `tasks.document_id` to `documents.id` (`src/rag/db/models.py`). |
| **9.5** | Retry write operations up to 3 times before marking task as failed | ✅ Implemented | `session_scope()` commits or rolls back; a failed Postgres write is a transient error, so the task is re-queued and retried 3 times before FAILED (`workers/tasks.py`). There is no per-write retry wrapper: see `docs/DECISIONS.md` 2026-10-27. |
| **9.x** (added) | Deletes keep PostgreSQL and Qdrant in sync | ✅ Implemented | `DELETE /api/v1/documents/{source_type}/{source_document_id}` removes Qdrant points then the row (cascade); a sweep (`document_service.sweep_orphans`, run on worker start and via `scripts/sweep_orphans.py`) removes vectors whose row was deleted manually (2026-10-18, FEAT-003). |

---

### Requirement 10: Multi-Modal Data Support
*User Story: As a system operator, I want the system to handle documents containing both text and image content, so that all modalities of corporate knowledge are searchable.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **10.1** | Extract image references, alt-text, and captions as separate elements | ✅ Implemented | Markdown (`![caption](url "alt")`), wiki `![[file|alt]]` and HTML `<img>` refs, merged by URL with the structured `metadata.images` (alt, caption, surrounding_context; BUG-018). **The image itself is read**: `services/image_analysis` OCRs each image (RapidOCR; FEAT-010), 134/134 words on the simulation images. |
| **10.2** | Treat image metadata as text content eligible for chunking and embedding | ✅ Implemented | `image_chunks`: alt, caption, context and the OCR text, windowed like body text, tagged `IMAGE_DERIVED` (`src/rag/services/chunking.py`). |
| **10.3** | Generate embeddings for image-derived text chunks using same model | ✅ Implemented | `EmbeddingService.embed_children` embeds text and image-derived children with the same bge model (384 dims); smoke: a word present only as pixels is found by search. |
| **10.4** | Record content modality (`text`, `image_derived`) in Metadata Store & Vector Store | ✅ Implemented | Stored in PostgreSQL `chunks.modality` and indexed in Qdrant payload schema index (`modality`). |

---

### Requirement 11: Ingestion API
*User Story: As a system operator, I want a well-defined API for submitting documents, so that corporate data sources can be connected programmatically.*

| Criteria | Description | Status | Implementation Details / Artifacts |
| :--- | :--- | :---: | :--- |
| **11.1** | Expose RESTful API endpoint accepting document submission requests | ✅ Implemented | `POST /api/v1/documents` accepting `DocumentSubmissionRequest` (`src/rag/api/ingestion.py`). |
| **11.2** | Validate request against schema and return HTTP 422 for invalid payloads | ✅ Implemented | FastAPI + Pydantic schema validation returns standard `422 Unprocessable Entity` on malformed inputs (`src/rag/api/ingestion.py`). |
| **11.3** | Return HTTP 202 Accepted with assigned task ID and polling URL | ✅ Implemented | Returns `HTTP 202 Accepted` with payload `{"task_id": "...", "status_url": "/api/v1/tasks/{task_id}"}` (`src/rag/api/ingestion.py`). |
| **11.4** | Expose task status endpoint returning status, stage, and error details | ✅ Implemented | `GET /api/v1/tasks/{task_id}`: `status` (queued/processing/completed/failed, as in the design doc; BUG-015), `stage` (pipeline step), `error` (`src/rag/api/ingestion.py`). |
| **11.5** | Enforce 50MB request body size limit and return HTTP 413 | ✅ Implemented | `PayloadSizeLimitMiddleware` (ASGI) returns 413 on `Content-Length` > 50MB and on chunked bodies once the received bytes pass 50MB (BUG-013, 2026-10-27; live: 60 MB chunked -> 413). |
| **11.6** | Require authentication via API key (`X-API-Key`) | ✅ Implemented | `verify_api_key` dependency verifies key against `settings.API_KEYS`, rejecting unauthorized callers with `HTTP 401 Unauthorized` (`src/rag/api/auth.py`). |

---

## What Is Left To Implement (Roadmap to Code Freeze)

```
+---------------------------------------------------------------------------------------------------+
| SPRINT 6 (Oct 12 - Oct 18) | Semantic Search API (<2s SLA) & Outbound Webhook Engine  [DONE 10-22] |
|                             - Implement POST /api/v1/search with Qdrant filter translation         |
|                             - Implement HTTP 503 Retry-After fault tolerance                       |
|                             - Implement Webhook CRUD (/api/v1/webhooks)                            |
|                             - Implement HMAC-SHA256 signature event dispatching & 5x retry loop   |
|                             - Deliver Milestone Checkpoint B                                       |
+---------------------------------------------------------------------------------------------------+
| SPRINT 7 (Oct 19 - Oct 25) | Multi-Modal Enrichment, Smart Deduplication & Docker Stack           |
|                             - Advanced contextual alt-text chunk binding                           |
|                             - Fast SHA-256 deduplication bypass for unchanged re-submissions       |
|                             - Multi-container Docker Compose end-to-end integration testing        |
+---------------------------------------------------------------------------------------------------+
| SPRINT 8 (Oct 26 - Oct 31) | System Hardening, Corporate Mock Datasets & E2E Regression           |
|                             - Synthetic datasets (1,000+ enterprise documents)                    |
|                             - Final regression suite execution & performance verification          |
|                             - NOVEMBER 1, 2026: HARD CODE FREEZE                                   |
+---------------------------------------------------------------------------------------------------+
```

---

## Requirements review (2026-10-27): are the spec's choices correct, best practice and feasible?

| Spec item | Verdict | What we do instead, and why |
| :--- | :--- | :--- |
| 5.1 / design: `all-MiniLM-L6-v2` for 512-token chunks | ❌ Not feasible as written | MiniLM truncates at 256 word pieces, so half of each chunk is never embedded (BUG-008). `BAAI/bge-small-en-v1.5`: same 384 dims, 512 window. |
| 4.1: flat 512 / 50-overlap chunks | ⚠️ Works, not best | Parent/child: 512 parents (overlap 0) returned, 128/16 children matched. ctx2000 85.3 -> 100 (EXP-001). |
| 7.1: pure vector similarity | ⚠️ Works, not best | Hybrid dense + BM25 + cross-encoder rerank handles exact ids (INC-9481) and look-alikes. Top-1 31 -> 38/38. p50 ~0.35 s, inside the 2 s SLA. |
| Design: `qdrant.search(...)` | ⚠️ Deprecated API | `query_points` (qdrant-client 1.10+). |
| Design: in-process `asyncio.sleep` webhook retries | ⚠️ Blocks a worker for up to 31 s | Celery countdown retries on the `low_priority` queue, same 1/2/4/8/16 s schedule. |
| 8.5 / design: unhealthy "until manually re-enabled" | ⚠️ No re-enable path specified | Re-register the webhook. A `POST /webhooks/{id}/enable` is proposed, not built. |
| 9.5: retry each metadata write 3x | ✅ Feasible | Met by the task-level retry (one place, visible in the stage history). |
| 1.4: retry an unreachable source | ✅ (n/a for push sources) | Sources push to the API; the worker retry covers extraction failures. |
| 11.6: API key on all ingestion/search endpoints | ⚠️ Gap by design | `/api/v1/visualize/*` (demo) is open. Disable it or put it behind the key before any real deployment. |
| 3.2: FIFO per priority | ✅ | Redis lists + `acks_late` + prefetch 1. A retried task re-enters at the back (inherent to retries). |
| Everything else (3.1 <500 ms, 6.2 indexes, 6.3 replace, 7.3 filters, 7.6 503, 8.3/8.6 payload + HMAC, 9.2 unique key, 10.x modality, 11.2/11.3) | ✅ Correct and standard | As specified. |

## Plan tasks still open (2026-10-27)
- **12.2 Docker Compose end-to-end**: files changed 2026-10-27 (CPU torch, OCR libs + model warm-up, one-shot `migrate` service, `hf_cache` volume, `extra_hosts`); migrations verified on an empty DB (0001-0003, 5 tables). `docker compose up --build` **not yet verified**: the build was stopped because the machine ran low on memory.
- **Property tests (`*`)**: done 2026-10-27, `tests/properties/` covers Properties 1-27 with hypothesis (FEAT-011); Property 8 found BUG-016. Property 27 also checked live (8/8 tasks started in submit order).
- **Experiment F** (stale-first ranking 7/13): open retrieval-quality item, beyond the spec.
