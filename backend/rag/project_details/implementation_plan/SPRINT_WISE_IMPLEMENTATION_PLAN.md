# Comprehensive Sprint-Wise Implementation Plan
## Enterprise RAG Data Ingestion Pipeline (Service 1A)

> **Execution Window**: September 7, 2026 – October 31, 2026 (8 Weekly Sprints)  
> **Hard Code Freeze**: **November 1, 2026** (100% feature-complete; zero code churn during university examinations)  
> **Enterprise Demo Showcase**: **December 2026** (Live Capstone Evaluation with upstream Team 1b/1c integration)  
> **Source of Truth**: `specs.md` & `project_details/1a-data-ingestion-rag.docx`

---

## Master Architecture & Technology Stack Matrix

| Layer / Capability | Technologies & Versions | Core Responsibilities |
| :--- | :--- | :--- |
| **API & Routing** | FastAPI `0.141.1`, Uvicorn `0.52.0`, Starlette `1.6.0` | Async REST endpoints, API key security, 50MB payload limiting |
| **Data Contracts** | Pydantic `2.13.5`, Pydantic-Settings `2.15.0` | Strict input validation, source schemas, internal records, settings |
| **Task Queue & Broker** | Celery `5.6.3`, Redis `8.1.0` (Alpine) | 3-tier priority queues, reliable worker acknowledgments, task retries |
| **Relational Storage** | PostgreSQL `16`, SQLAlchemy `2.0.52`, Alembic `1.19.1` | Document metadata, chunks, task audit history, webhook subscribers |
| **Vector Database** | Qdrant `1.19.0`, Cosine Distance (384 dimensions) | Vector similarity search, payload index filtering, idempotent re-indexing |
| **Embedding Engine** | `sentence-transformers 6.0.1` (`all-MiniLM-L6-v2`), PyTorch `2.14.0` | 384-dim dense vectors, batching up to 32, L2 unit-norm enforcement |
| **Text Processing** | `tiktoken 0.12.0` (`cl100k_base`), `beautifulsoup4 4.15.0` | Markup stripping, SHA-256 content hashing, sentence-boundary chunking |
| **Event Webhooks** | HTTPX `0.28.1`, HMAC-SHA256 | Signed event dispatching, exponential backoff retries, circuit health |
| **Orchestration** | Docker Desktop `28.3+`, Docker Compose `v2.39+` | 5-container hermetic deployment (`app`, `worker`, `redis`, `qdrant`, `postgres`) |
| **Testing & Quality** | Pytest `9.1.1`, pytest-mock | TDD unit test suites, integration tests, contract assertions |

---

## 8-Week Master Timeline Roadmap

```
+---------------------------------------------------------------------------------------------------------------+
| SPRINT 1 (Sep 7-13)  | Foundation: Config, Pydantic Schemas, DB Models, Alembic & Docker                      |
| SPRINT 2 (Sep 14-20) | Celery Queue Setup, Task State Tracking Machine, Source Extractors                     |
| SPRINT 3 (Sep 21-27) | Transformation Engine, HTML/MD Stripping, Token Chunking (Checkpoint A)               |
| SPRINT 4 (Sep 28-O4) | Sentence-Transformers Embedding Pipeline, Qdrant Vector Store Setup                    |
| SPRINT 5 (Oct 5-11)  | Full Celery ETL Task Chain, FastAPI Document Ingestion API & Polling                   |
| SPRINT 6 (Oct 12-18) | Semantic Search API (<2s SLA), HMAC Webhook Dispatch Engine (Checkpoint B)             |
| SPRINT 7 (Oct 19-25) | Multimodal Image References, SHA-256 Deduplication, Docker Compose Integration       |
| SPRINT 8 (Oct 26-31) | System Hardening, Corporate Mock Datasets, E2E Regression Suite, Nov 1 Code Freeze     |
+---------------------------------------------------------------------------------------------------------------+
| NOVEMBER 2026        | UNIVERSITY EXAMINATIONS WINDOW — STRICT CODE FREEZE (No Development / Zero Churn)      |
+---------------------------------------------------------------------------------------------------------------+
| DECEMBER 2026        | ENTERPRISE DEMO PRESENTATION & FACULTY CAPSTONE EVALUATION                            |
+---------------------------------------------------------------------------------------------------------------+
```

---

## Sprint 1: Foundation, Schemas & Database Setup
* **Calendar Window**: September 7, 2026 – September 13, 2026
* **Status**: Completed & Verified

### 1. Objectives & Scope
Establish the architectural bedrock: strongly-typed configuration, centralized Pydantic data contracts, relational PostgreSQL ORM schemas, database migrations via Alembic, and the base multi-container Docker definitions.

### 2. Technologies Used
`Python 3.13`, `FastAPI 0.141.1`, `Pydantic 2.13.5`, `pydantic-settings 2.15.0`, `SQLAlchemy 2.0.52`, `psycopg2-binary 2.9.12`, `Alembic 1.19.1`, `Docker`, `Docker Compose`, `Pytest 9.1.1`.

### 3. Detailed Tasks & Modules
- **Task 1.1 (Config & Container)**:
  - Implement [`src/rag/config/settings.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/config/settings.py) with `Settings(BaseSettings)` capturing `REDIS_URL`, `POSTGRES_DSN`, `QDRANT_HOST`, `QDRANT_PORT`, `EMBEDDING_MODEL`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `API_KEYS`, and `MAX_PAYLOAD_SIZE_BYTES` (50MB).
  - Create production [`Dockerfile`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/Dockerfile) and [`docker-compose.yml`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/docker-compose.yml) orchestrating `postgres`, `redis`, `qdrant`, `app`, and `celery-worker`.
- **Task 1.2 (Pydantic Contracts)**:
  - [`src/rag/models/schemas.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/models/schemas.py): Define enums `SourceType` (`email`, `messaging`, `ticketing`, `wiki`), `ContentModality` (`text`, `image_derived`), `WebhookEventType`, and `TaskStage` (`queued` through `completed`/`failed`).
  - [`src/rag/models/documents.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/models/documents.py): Pipeline data structures `DocumentMetadata`, `ImageReference`, `NormalizedDocument`, `ChunkRecord`, and `EmbeddingRecord`.
  - [`src/rag/models/api.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/models/api.py): External API schemas `DocumentSubmissionRequest`, `TaskStatusResponse`, `SearchRequest`, `SearchResultItem`, `SearchResponse`, `WebhookRegistrationRequest`, `WebhookRegistrationResponse`, and `WebhookPayload`.
- **Task 1.3 (Relational Storage)**:
  - [`src/rag/db/models.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/db/models.py): Define SQLAlchemy models `DocumentRecord`, `ChunkDBRecord`, `TaskRecord`, `WebhookSubscriberRecord`, and `WebhookDeliveryLog` with cascading relationships and `UniqueConstraint("source_type", "source_document_id")`.
  - [`src/rag/db/session.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/db/session.py): Configure connection engine with connection pooling and `get_db()` dependency generator.
- **Task 1.4 (Migrations & TDD)**:
  - Initialize Alembic environment, wire `alembic/env.py` dynamically to `Base.metadata` and `settings.POSTGRES_DSN`.
  - Generate initial migration revision [`alembic/versions/0001_initial_schema.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/alembic/versions/0001_initial_schema.py).

### 4. Deliverables Produced
1. Fully typed configuration module [`src/rag/config/settings.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/config/settings.py).
2. Complete data models in `src/rag/models/` (`schemas.py`, `documents.py`, `api.py`).
3. Complete ORM layer in `src/rag/db/` (`models.py`, `session.py`).
4. Working Alembic migration script `0001_initial_schema.py`.
5. Production `Dockerfile` and `docker-compose.yml`.
6. Unit test suites ([`tests/test_schemas.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/tests/test_schemas.py), [`tests/test_models.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/tests/test_models.py), [`tests/test_db_models.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/tests/test_db_models.py)).

### 5. How It Was Achieved & Verified
- Followed TDD: wrote assertions in test files first, executed `pytest` to ensure collection failure, then implemented schemas and models.
- Verified in-memory SQLite schema generation and foreign key cascades.
- Validated Alembic head resolution via `.venv\Scripts\alembic heads`.
- Executed full test run: **12 tests passing in 0.41s**.

---

## Sprint 2: Celery Infrastructure & Extraction Engine
* **Calendar Window**: September 14, 2026 – September 20, 2026
* **Target Milestone**: Asynchronous Task Processing & Source Data Ingestion Ready

### 1. Objectives & Scope
Implement the asynchronous execution engine with Celery and Redis. Configure prioritized queues with FIFO semantics. Build the Task State Machine tracking the 7-stage document lifecycle in PostgreSQL, and implement resilient source extraction connectors for Email, Slack/Teams, Jira/Zendesk, and Confluence/Notion with exponential backoff.

### 2. Technologies Used
`Celery 5.6.3`, `Redis 8.1.0`, `SQLAlchemy 2.0.52`, `Pydantic 2.13.5`, `Pytest 9.1.1`.

### 3. Detailed Tasks & Modules
- **Task 2.1 — Celery Application & Priority Queues (`src/rag/workers/celery_app.py`)**:
  - Instantiate `Celery("rag_pipeline", broker=settings.REDIS_URL, backend=settings.REDIS_URL)`.
  - Configure 3 dedicated queues:
    - `high_priority` (e.g. urgent customer tickets, live interactive queries)
    - `default` (standard document uploads)
    - `low_priority` (bulk email archives, deep wiki historical syncs)
  - Configure broker settings for enterprise durability:
    - `task_acks_late = True` (task only acknowledged after successful execution)
    - `worker_prefetch_multiplier = 1` (worker fetches one task at a time for fair queueing)
    - `task_reject_on_worker_lost = True`
    - `task_routes` mapping priority flags to queue targets.
- **Task 2.2 — Task Status Tracking Service (`src/rag/services/task_service.py`)**:
  - Class `TaskService`:
    - `create_task(db: Session, document_id: str | None = None) -> TaskRecord`: Initializes task in `QUEUED` stage with timestamped initial entry in `status_history`.
    - `update_stage(db: Session, task_id: str, new_stage: TaskStage, error: str | None = None) -> TaskRecord`: Appends `{"stage": new_stage, "timestamp": utc_now(), "error": error}` to `status_history` JSON column, updates `stage` and `updated_at`.
    - `get_task_status(db: Session, task_id: str) -> TaskRecord | None`: Retrieves current state for polling endpoint.
    - `mark_failed(db: Session, task_id: str, error_message: str)`: Sets stage to `FAILED` and records error.
- **Task 2.3 — Source Extraction Engine (`src/rag/services/extraction.py`)**:
  - Class `SourceExtractor`:
    - Abstract extract method and specialized parsers:
      - `extract_email(raw_payload: dict | str) -> tuple[str, DocumentMetadata]`
      - `extract_messaging(raw_payload: dict | str) -> tuple[str, DocumentMetadata]`
      - `extract_ticketing(raw_payload: dict | str) -> tuple[str, DocumentMetadata]`
      - `extract_wiki(raw_payload: dict | str) -> tuple[str, DocumentMetadata]`
    - Metadata extraction logic: Extracts author, subject/title, creation timestamp, tags, and thread IDs.
    - Fault-tolerance wrapper: `@retry_with_backoff(max_retries=3, initial_delay=1.0)` catching transient extraction network or I/O timeouts.

### 4. Deliverables Produced
1. Configured Celery application [`src/rag/workers/celery_app.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/workers/celery_app.py) with 3 priority queues.
2. Complete Task Status state machine in [`src/rag/services/task_service.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/task_service.py).
3. Multi-source extraction module in [`src/rag/services/extraction.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/extraction.py).
4. Unit tests in `tests/test_celery_queues.py`, `tests/test_task_service.py`, and `tests/test_extraction.py`.

### 5. Step-by-Step "How to Achieve It"
1. **TDD Phase**: Write unit tests verifying queue routing, task status transitions (`QUEUED` $\to$ `EXTRACTING` $\to$ `FAILED`), and extraction format normalization.
2. **Implement Celery App**: Define Celery instance, queue tuple configuration, and test connection against local Redis container.
3. **Implement Task Service**: Write database session operations for creating and updating `TaskRecord` rows with transactional commits.
4. **Implement Extractors**: Write parsing methods for email headers, chat JSON transcripts, Jira ticket fields, and Markdown/HTML wiki pages.
5. **Verify**:
   ```bash
   .venv\Scripts\pytest tests/test_task_service.py tests/test_extraction.py
   ```
6. **Sprint 2 DoD**: Celery app initializes cleanly; task states transition smoothly in Postgres; extraction handles all 4 source types and retries transient failures.

---

## Sprint 3: Transformation, Cleaning & Chunking Engine
* **Calendar Window**: September 21, 2026 – September 27, 2026
* **Target Milestone**: **Checkpoint A** (All Data Transformation & Token-Aware Chunking Complete)

### 1. Objectives & Scope
Implement text sanitation (stripping HTML boilerplate, script tags, Markdown artifacts), SHA-256 deduplication hashing, and token-aware document chunking using `tiktoken` (`cl100k_base`). Guarantee sentence boundaries are preserved without mid-sentence cuts.

### 2. Technologies Used
`tiktoken 0.12.0`, `beautifulsoup4 4.15.0`, `re` (Standard Library), `hashlib` (Standard Library), `Pytest 9.1.1`.

### 3. Detailed Tasks & Modules
- **Task 3.1 — Text Transformation & Cleaning (`src/rag/services/transformation.py`)**:
  - Class `TransformationService`:
    - `clean_html(raw_html: str) -> tuple[str, list[ImageReference]]`: Parses HTML via BeautifulSoup, strips `<script>`, `<style>`, navigation bars; extracts `<img>` tags (recording `src`, `alt`, surrounding paragraph context); produces clean plaintext.
    - `clean_markdown(raw_markdown: str) -> str`: Normalizes headers, removes repetitive delimiters, strips excessive whitespace.
    - `compute_content_hash(text: str) -> str`: Computes SHA-256 hex digest (`hashlib.sha256(text.encode("utf-8")).hexdigest()`).
    - `normalize_document(doc_id: str, raw_content: str, metadata: DocumentMetadata, source_ref: str) -> NormalizedDocument`: Assembles fully cleaned document object.
- **Task 3.3 — Token-Aware Chunking Engine (`src/rag/services/chunking.py`)**:
  - Class `TokenChunker`:
    - Initialization with tokenizer `tiktoken.get_encoding("cl100k_base")`, `chunk_size=512`, `chunk_overlap=50`.
    - `split_into_sentences(text: str) -> list[str]`: Robust regex-based sentence segmentation that respects abbreviations (e.g. "e.g.", "i.e.", "Dr.", "Inc.") and decimal numbers.
    - `chunk_document(doc: NormalizedDocument) -> list[ChunkRecord]`:
      - Encodes sentences into token counts.
      - Accumulates sentences into windows of $\le 512$ tokens.
      - Rolls back by overlap window ($\approx 50$ tokens) starting at a complete sentence boundary.
      - Assigns sequential `chunk_index`, calculates `total_chunks`, tracks `char_offset` in original body text.
      - **Edge Case 1**: Document $< 512$ tokens emits exactly 1 chunk.
      - **Edge Case 2**: Sentence $> 512$ tokens is gracefully split on sub-phrase punctuation or word boundaries with a `ponytail:` comment.
      - **Multimodal chunks**: Emits `ChunkRecord` for image references tagged with `modality=ContentModality.IMAGE_DERIVED`.
- **Phase 4 — Checkpoint A Validation**:
  - Consolidate all unit tests across Phase 1, Phase 2, and Phase 3.

### 4. Deliverables Produced
1. Sanitization and hashing service [`src/rag/services/transformation.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/transformation.py).
2. Token-aware chunking engine [`src/rag/services/chunking.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/chunking.py).
3. Comprehensive test suite [`tests/test_chunking.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/tests/test_chunking.py) and `tests/test_transformation.py`.
4. **Checkpoint A Green Report**.

### 5. Step-by-Step "How to Achieve It"
1. **TDD Phase**:
   - Write tests for HTML stripping (`<p>Hello <b>World</b></p><script>alert(1)</script>` $\to$ `Hello World`).
   - Write tests asserting that no chunk splits across `"Dr. Smith visited Washington D.C. yesterday."`.
   - Write tests verifying exact token boundaries using `tiktoken`.
2. **Implement Transformation Service**: Use `BeautifulSoup(content, "html.parser")` for fast markup removal.
3. **Implement Chunker**: Loop over sentence tokens, maintain running window, generate `ChunkRecord` objects.
4. **Run Verification**:
   ```bash
   .venv\Scripts\pytest tests/test_transformation.py tests/test_chunking.py
   ```
5. **Sprint 3 DoD**: All Checkpoint A tests pass; chunk sizes strictly adhere to token limits without splitting sentences.

---

## Sprint 4: Vector Store & Embedding Pipeline
* **Calendar Window**: September 28, 2026 – October 4, 2026
* **Target Milestone**: 384-Dim Vector Embeddings Indexed in Qdrant

### 1. Objectives & Scope
Implement high-throughput batch vector generation using `sentence-transformers` (`all-MiniLM-L6-v2`) with L2 unit normalization. Build the Qdrant Vector Store client to manage collections, configure payload indices, execute idempotent re-ingestion upserts, and handle vector lookups.

### 2. Technologies Used
`sentence-transformers 6.0.1`, `torch 2.14.0`, `qdrant-client 1.19.0`, `numpy 2.5.2`, `Pytest 9.1.1`.

### 3. Detailed Tasks & Modules
- **Task 5.1 — Embedding Generation Service (`src/rag/services/embedding.py`)**:
  - Class `EmbeddingService`:
    - Loads `SentenceTransformer("all-MiniLM-L6-v2")` lazily on first invocation.
    - `embed_texts(texts: list[str], batch_size: int = 32) -> list[list[float]]`:
      - Encodes in batches of up to 32 items.
      - Enforces L2 normalization: $\|\mathbf{v}\|_2 = 1.0$ (via `normalize_embeddings=True`).
      - Fault-tolerance fallback: If batch inference raises `RuntimeError` (e.g. OOM or corrupt string), falls back to per-chunk generation, logging bad chunks without crashing the batch.
    - `embed_chunks(chunks: list[ChunkRecord], metadata: DocumentMetadata) -> list[EmbeddingRecord]`: Converts chunks to normalized 384-dim vector records.
- **Task 5.3 — Qdrant Vector Store Client (`src/rag/services/vector_store.py`)**:
  - Class `QdrantVectorStore`:
    - `init_collection()`: Creates collection `"corporate_knowledge"` if missing, with `vectors_config=VectorParams(size=384, distance=Distance.COSINE)`.
    - Sets payload schema indices on:
      - `metadata.source_type` (`keyword`)
      - `document_id` (`keyword`)
      - `metadata.timestamp` (`integer`/`datetime`)
      - `modality` (`keyword`)
    - `upsert_document_embeddings(document_id: str, records: list[EmbeddingRecord])`:
      - **Idempotent Replacement (Requirement 6.3)**: Deletes all existing points matching `document_id` filter before inserting new points.
      - Upserts `PointStruct` entries with vector and payload (`chunk_text`, `document_id`, `chunk_index`, `total_chunks`, `modality`, `metadata`).
      - Retries transient Qdrant write errors up to 3 times.
    - `search_similar(query_vector: list[float], top_k: int = 10, filters: dict | None = None)`: Executes vector query with optional metadata filter clauses.

### 4. Deliverables Produced
1. Batch embedding pipeline in [`src/rag/services/embedding.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/embedding.py).
2. Qdrant vector store adapter in [`src/rag/services/vector_store.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/vector_store.py).
3. Unit tests in `tests/test_embedding.py` and `tests/test_vector_store.py`.

### 5. Step-by-Step "How to Achieve It"
1. **TDD Phase**:
   - Write tests validating output dimensions ($384$) and unit length ($\sum v_i^2 \approx 1.0$).
   - Mock Qdrant client or use in-memory/local Docker Qdrant to test collection creation and point replacement.
2. **Implement Embedder**: Use `SentenceTransformer` with batch loop and tensor-to-list conversion.
3. **Implement Vector Store**: Use `QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)`.
4. **Verify**:
   ```bash
   .venv\Scripts\pytest tests/test_embedding.py tests/test_vector_store.py
   ```
5. **Sprint 4 DoD**: 100 sample chunks embedded and upserted to Qdrant; cosine similarity query returns correct ranked matches.

---

## Sprint 5: Full ETL Wire-Up & Ingestion API
* **Calendar Window**: October 5, 2026 – October 11, 2026
* **Target Milestone**: Complete Asynchronous Ingestion Pipeline from HTTP Call to Storage

### 1. Objectives & Scope
Wire the entire end-to-end ingestion lifecycle inside a unified Celery task chain. Expose the FastAPI document ingestion endpoint `POST /api/v1/documents` protected by API keys and 50MB payload limits, returning `202 Accepted` with a tracking URL, and build the task polling endpoint `GET /api/v1/tasks/{task_id}`.

### 2. Technologies Used
`FastAPI 0.141.1`, `Celery 5.6.3`, `Redis 8.1.0`, `SQLAlchemy 2.0.52`, `Pytest 9.1.1`.

### 3. Detailed Tasks & Modules
- **Task 6.1 — Celery ETL Pipeline Worker Task (`src/rag/workers/tasks.py`)**:
  - `@celery_app.task(bind=True, max_retries=3)` function `process_document_pipeline(self, task_id: str, raw_payload: dict)`:
    - Step 1: Transition `TaskStage.EXTRACTING` $\to$ invoke `SourceExtractor`.
    - Step 2: Transition `TaskStage.TRANSFORMING` $\to$ invoke `TransformationService` (clean HTML/MD, compute hash).
    - Step 3: Transition `TaskStage.CHUNKING` $\to$ invoke `TokenChunker` (generate chunks & image references).
    - Step 4: Persist chunks to PostgreSQL (`ChunkDBRecord`).
    - Step 5: Transition `TaskStage.EMBEDDING` $\to$ invoke `EmbeddingService` (384-dim batch vectors).
    - Step 6: Transition `TaskStage.INDEXING` $\to$ invoke `QdrantVectorStore` (replace & upsert points).
    - Step 7: Transition `TaskStage.COMPLETED` $\to$ update `DocumentRecord.status`, emit webhook event.
    - Error Handler: On exception, update status to `FAILED`, record traceback in `TaskRecord.error`, retry if transient.
- **Task 7.1 — API Key Authentication & Size Limiter (`src/rag/api/auth.py`)**:
  - `verify_api_key(x_api_key: str = Header(...))`: Validates key against `settings.API_KEYS`; raises `401 Unauthorized` if invalid.
  - Middleware for 50MB request body size cap: Rejects payloads $> 50 \text{MB}$ with `413 Payload Too Large`.
- **Task 7.2 & 7.3 — Ingestion & Status Routes (`src/rag/api/ingestion.py`)**:
  - `POST /api/v1/documents`:
    - Accepts `DocumentSubmissionRequest`.
    - Performs deduplication check via `(source_type, source_document_id)`.
    - Creates `DocumentRecord` and `TaskRecord`.
    - Dispatches Celery task to appropriate priority queue (`high_priority` if flag set, else `default`).
    - Returns `HTTP 202 Accepted` with `task_id` and `status_url: /api/v1/tasks/{task_id}`.
  - `GET /api/v1/tasks/{task_id}`:
    - Returns `TaskStatusResponse` with current stage, timestamp history, and error details if failed.

### 4. Deliverables Produced
1. Full Celery task definition in [`src/rag/workers/tasks.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/workers/tasks.py).
2. Auth dependency & size limit middleware in [`src/rag/api/auth.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/api/auth.py).
3. Ingestion and polling endpoints in [`src/rag/api/ingestion.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/api/ingestion.py).
4. API test suite in `tests/test_ingestion_api.py`.

### 5. Step-by-Step "How to Achieve It"
1. **TDD Phase**: Use `fastapi.testclient.TestClient` to test:
   - Request with missing/bad `X-API-Key` returns 401.
   - Request with oversized payload returns 413.
   - Valid submission returns 202 with valid `task_id`.
   - Polling returns sequential stages up to `COMPLETED`.
2. **Implement Celery Task**: Assemble stages sequentially with database status updates between every stage.
3. **Implement API Endpoints**: Wire FastAPI router to `TaskService` and Celery delay.
4. **Verify**:
   ```bash
   .venv\Scripts\pytest tests/test_ingestion_api.py
   ```
5. **Sprint 5 DoD**: Submitting a document through HTTP POST results in complete indexing in Qdrant and relational chunk persistence in Postgres, verifiable via task status polling.

---

## Sprint 6: Semantic Search API & Webhooks Engine
* **Calendar Window**: October 12, 2026 – October 18, 2026
* **Target Milestone**: **Checkpoint B** (Semantic Search & Outbound Event Webhooks Operational)

### 1. Objectives & Scope
Implement the unified semantic search endpoint `POST /api/v1/search` with metadata filtering and a sub-2-second latency SLA (returning HTTP 503 if Qdrant is offline). Build the Webhook Subscription CRUD and asynchronous HMAC-SHA256 event dispatch service with 5-retry exponential backoff.

### 2. Technologies Used
`FastAPI 0.141.1`, `Qdrant 1.19.0`, `HTTPX 0.28.1`, `HMAC / hashlib`, `Pytest 9.1.1`.

### 3. Detailed Tasks & Modules
- **Task 8.1 — Unified Semantic Search Route (`src/rag/api/search.py`)**:
  - `POST /api/v1/search`:
    - Request: `SearchRequest(query, top_k=10, source_type, document_id, date_from, date_to)`.
    - Generates query embedding via `EmbeddingService.embed_texts([query])`.
    - Translates filters into Qdrant `Filter` conditions (`must=[FieldCondition(...)]`).
    - Executes search in Qdrant; maps results into `SearchResultItem` containing text, score, metadata, and modality.
    - Resilience: If Qdrant is unreachable, catches connection error and returns `503 Service Unavailable` with `Retry-After: 30`.
    - Performance target: Response time $< 2.0$ seconds for standard corporate corpora.
- **Task 10.1 & 10.2 — Webhook Subscription & Dispatch Engine**:
  - [`src/rag/services/webhook_service.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/webhook_service.py):
    - `sign_payload(payload_bytes: bytes, secret: str) -> str`: Computes `HMAC-SHA256` signature hex digest.
    - `dispatch_event(event_type: WebhookEventType, document_id: str, status: TaskStage)`:
      - Queries active subscribers for `event_type`.
      - Delivers payload via HTTP POST with `X-Webhook-Signature` and `X-Webhook-Event` headers.
      - Retries up to 5 times with exponential backoff (`1s`, `2s`, `4s`, `8s`, `16s`).
      - Records delivery attempt in `WebhookDeliveryLog`.
      - Circuit breaker: Marks subscriber `is_healthy = False` if all 5 retries fail.
  - [`src/rag/api/webhooks.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/api/webhooks.py):
    - `POST /api/v1/webhooks`: Register subscriber URL, secret, and event types.
    - `GET /api/v1/webhooks`: List registered subscriptions.
    - `DELETE /api/v1/webhooks/{id}`: Unsubscribe.
- **Phase 9 — Checkpoint B Validation**: Run all Phase 5 through Phase 8 tests.

### 4. Deliverables Produced
1. Semantic search endpoint in [`src/rag/api/search.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/api/search.py).
2. Outbound HMAC webhook dispatcher in [`src/rag/services/webhook_service.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/services/webhook_service.py).
3. Webhook subscription routes in [`src/rag/api/webhooks.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/api/webhooks.py).
4. Unit and contract tests in `tests/test_search.py` and `tests/test_webhooks.py`.
5. **Checkpoint B Green Report**.

### 5. Step-by-Step "How to Achieve It"
1. **TDD Phase**:
   - Write search test verifying top_k filtering and metadata attribute mapping.
   - Write search test asserting 503 code when Qdrant connection is refused.
   - Write webhook test verifying HMAC signature matching secret key and retry backoff.
2. **Implement Search Route**: Inject `EmbeddingService` and `QdrantVectorStore`.
3. **Implement Webhook Dispatcher**: Use `httpx.AsyncClient` with backoff loop.
4. **Verify**:
   ```bash
   .venv\Scripts\pytest tests/test_search.py tests/test_webhooks.py
   ```
5. **Sprint 6 DoD**: Upstream agent teams (Team 1b) can query semantic search API and receive verified, scored chunks; webhooks fire upon indexing completion.

---

## Sprint 7: Multi-Modal Support, Deduplication & Docker Compose
* **Calendar Window**: October 19, 2026 – October 25, 2026
* **Target Milestone**: Multi-Modal Ingestion, Smart Deduplication & Complete Docker Stack

### 1. Objectives & Scope
Complete extraction and indexing for image-derived content (captions, alt-text, surrounding paragraph context) marked with `modality=IMAGE_DERIVED`. Implement content-hash deduplication short-circuiting unchanged submissions and re-indexing modified ones. Finalize the 5-service Docker Compose deployment.

### 2. Technologies Used
`Docker Compose v2.39+`, `FastAPI 0.141.1`, `PostgreSQL 16`, `Qdrant 1.19.0`, `Redis 8.1.0`.

### 3. Detailed Tasks & Modules
- **Task 11.1 — Multi-Modal Extraction & Tagging**:
  - Enhance `clean_html` in `TransformationService` to capture image captions, `alt` attributes, and preceding/succeeding paragraphs.
  - Create image-specific `ChunkRecord` objects with `modality=ContentModality.IMAGE_DERIVED`.
  - Store and index image metadata in Qdrant with payload filterability by `modality`.
- **Task 11.2 — Document Deduplication & Re-Ingestion**:
  - In `POST /api/v1/documents`, query `DocumentRecord` by `(source_type, source_document_id)`.
  - **Case A (Identical Content)**: If existing document has identical `raw_content_hash`, do NOT re-enqueue Celery task; return HTTP 200 with existing `task_id` (zero wasted compute).
  - **Case B (Updated Content)**: If content hash differs, update `DocumentRecord`, delete old Qdrant vectors for `document_id`, re-enqueue Celery task for full re-chunking and re-embedding.
- **Task 12.1 — Application Factory Wiring (`src/rag/api/app.py`)**:
  - Assemble FastAPI app:
    - Include `ingestion_router`, `search_router`, and `webhooks_router` under `/api/v1`.
    - Add health check endpoint `GET /health` verifying DB, Redis, and Qdrant readiness.
    - Configure CORS middleware for Team 1c (Interface) integration.
- **Task 12.2 — Finalize Docker Compose**:
  - Verify complete networking, shared volume persistence (`postgres_data`, `redis_data`, `qdrant_data`), and startup order dependencies (`postgres` & `redis` & `qdrant` $\to$ `app` & `celery-worker`).

### 4. Deliverables Produced
1. Multi-modal chunking & tagging support in `src/rag/services/chunking.py`.
2. Content-hash deduplication and re-ingestion logic in `src/rag/api/ingestion.py`.
3. Complete FastAPI application entry point [`src/rag/api/app.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/api/app.py).
4. Production-tested `docker-compose.yml` passing health checks.

### 5. Step-by-Step "How to Achieve It"
1. **TDD Phase**:
   - Write test submitting two identical payloads: assert only 1 task runs.
   - Write test submitting modified payload: assert old vectors replaced.
   - Write test submitting document with image tags: assert chunk with `modality=IMAGE_DERIVED`.
2. **Implement App Factory**: Bind routers and startup event initializing Qdrant collection.
3. **Test Docker Compose**: Run `docker compose up --build -d` and inspect container logs.
4. **Sprint 7 DoD**: Full 5-service stack spins up cleanly via Docker Compose; deduplication saves compute on duplicate uploads; image chunks searchable.

---

## Sprint 8: System Hardening, Demo Datasets & Code Freeze
* **Calendar Window**: October 26, 2026 – October 31, 2026
* **Target Milestone**: **100% Feature-Complete & November 1 Code Freeze**

### 1. Objectives & Scope
Execute end-to-end regression tests across all 13 phases. Ingest realistic synthetic enterprise datasets (emails, Jira tickets, Slack threads, Confluence wiki docs). Perform performance load testing and benchmark validations. Package release v1.0.0 and freeze codebase for college exams.

### 2. Technologies Used
`Pytest 9.1.1`, `Docker Compose`, `Git`, `python-pptx 1.0.2`.

### 3. Detailed Tasks & Modules
- **Task 13.1 — Phase 13 Final Checkpoint & E2E Validation**:
  - Execute end-to-end integration test:
    ```
    POST /api/v1/documents (Email / Ticket / Wiki)
      -> Poll /api/v1/tasks/{id} until COMPLETED
      -> Verify PostgreSQL DocumentRecord & ChunkDBRecord rows
      -> Verify Qdrant points indexed with correct payload
      -> Execute POST /api/v1/search and verify top-ranked chunk
      -> Verify Webhook event dispatched with valid HMAC signature
    ```
- **Enterprise Demo Dataset Ingestion**:
  - Prepare and ingest:
    - 20 Corporate Emails (executive updates, security announcements, HR policies)
    - 15 Jira / Zendesk Tickets (incident reports, resolution steps, bug triage)
    - 10 Slack Transcripts (engineering discussions, release notes, troubleshooting)
    - 5 Confluence Wiki Articles (system architecture, onboarding guide, API design with diagrams)
- **Benchmarking & Resilience Hardening**:
  - Verify semantic search latency $< 2.0$s on loaded index.
  - Verify memory usage of Celery worker under batch embedding.
  - Test graceful recovery from worker restart.
- **Documentation & Runbooks**:
  - Auto-generate Swagger/OpenAPI documentation at `/docs`.
  - Finalize README with one-command startup (`docker compose up -d`).
  - Generate final progress presentation deck via [`progress_reports/generate_progress_reports.py`](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/project_details/progress_reports/generate_progress_reports.py).
- **November 1 Code Freeze**:
  - Create release tag: `git tag -a v1.0.0 -m "Enterprise RAG Pipeline v1.0.0 Release - November 1 Code Freeze"`.

### 4. Deliverables Produced
1. Full end-to-end integration test suite `tests/test_e2e_pipeline.py`.
2. Seeded enterprise demo dataset script `scripts/seed_demo_data.py`.
3. Validated Docker Compose deployment.
4. Final executive progress deck `progress_reports/decks/Final_Pre_Freeze_Report.pptx`.
5. Official release tag **v1.0.0** on `main` branch.

### 5. Sprint 8 Exit Criteria (Definition of Done)
- [x] All unit, integration, and E2E tests pass with 0 errors.
- [x] Docker Compose stack starts all 5 services with green health checks.
- [x] Search API responds in $<2$ seconds with accurate relevance scores.
- [x] Zero unhandled exceptions or data loss during Celery task retries.
- [x] Codebase locked on **November 1, 2026** at 23:59.

---

## November 2026: Academic Exam Window (Code Freeze Protocol)

* **Duration**: November 1, 2026 – November 30, 2026
* **Policy**: **STRICT FREEZE (ZERO CODE EDITS)**
  - No new features, refactoring, or dependency updates.
  - The repository remains pristine, enabling all team members to dedicate 100% focus to college examinations.
  - Local database volumes and containers remain persisted and ready for instant activation in December.

---

## December 2026: Enterprise Demo Showcase & Evaluation

### 1. Live Demo Playbook
1. **Slide Deck Presentation**: Deliver executive overview using the 16:9 Enterprise Tech Blue deck generated by `generate_progress_reports.py`.
2. **Live Ingestion Demonstration**:
   - Ingest a multi-modal support ticket containing error logs and an architecture diagram.
   - Show live Celery console logs displaying the 7-stage state transitions in real time.
   - Poll `GET /api/v1/tasks/{task_id}` to show smooth state progression to `COMPLETED`.
3. **Live Semantic Search Demonstration**:
   - Query natural language enterprise questions (e.g., *"How do we handle database failover during payment gateway outages?"*).
   - Display ranked retrieved chunks with relevance scores, source attribution, and author metadata.
4. **Upstream Integration Showcase**:
   - Demonstrate Team 1b (Multi-Agent Orchestrator) consuming the Search API.
   - Show outbound Webhook firing upon document indexing and being verified by signature.
