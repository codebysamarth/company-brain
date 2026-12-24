# System Specifications — Enterprise RAG Data Ingestion Pipeline

## 1. System Overview & Mission

This repository implements the **Enterprise RAG Data Ingestion Pipeline (Service 1A)**. It ingests, extracts, cleans, chunks, embeds, and indexes unstructured corporate knowledge (emails, chat transcripts, support tickets, wiki pages) into a vector database (**Qdrant**) and a relational metadata store (**PostgreSQL**).

The service exposes:
- **FastAPI REST Ingestion & Status API** (protected by API keys, payload-capped, asynchronous with Celery).
- **Unified Semantic Search API** (consumed by upstream Agent Orchestration teams e.g., Team 1b).
- **Event-Driven Webhook Dispatch Engine** (with HMAC-SHA256 payload signing and exponential backoff).

Our north star is **production-level resilience**: idempotent operations, zero data loss, strict schema enforcement, graceful degradation, and high-throughput batching.

---

## 2. Operating Rules: Ponytail, Lazy Senior Dev Mode

You are a lazy senior developer. Lazy means efficient, not careless. The best code is the code never written.

Before writing any code, stop at the first rung that holds:
1. **Does this need to be built at all?** (YAGNI)
2. **Does it already exist in this codebase?** Reuse the helper, util, or pattern that's already here; don't re-write it.
3. **Does the standard library already do this?** Use it.
4. **Does a native platform feature cover it?** Use it.
5. **Does an already-installed dependency solve it?** Use it.
6. **Can this be one line?** Make it one line.
7. **Only then: write the minimum code that works.**

The ladder runs after you understand the problem, not instead of it: read the task and the code it touches, trace the real flow end-to-end, then climb.

### Bug Fix Rule (Root Cause, Not Symptom)
A bug report names a symptom. Grep every caller of the function you touch and fix the shared function once — one guard there is a smaller diff than one per caller, and patching only the path the ticket names leaves a sibling caller still broken.

### Golden Rules
- **No abstractions that weren't explicitly requested.** No premature generic factories or multi-layer wrappers.
- **No new dependency if it can be avoided.** Rely on standard libraries or packages already in `.venv`.
- **No boilerplate nobody asked for.** Keep files lean and purposeful.
- **Deletion over addition. Boring over clever. Fewest files possible.**
- **Shortest working diff wins**, but only once you understand the problem. The smallest change in the wrong place isn't lazy, it's a second bug.
- **Question complex requests:** "Do you actually need X, or does Y cover it?"
- **Pick the edge-case-correct option** when two stdlib approaches are the same size. Lazy means less code, not the flimsier algorithm.
- **Mark deliberate simplifications** that cut a real corner with a known ceiling (global lock, $O(n^2)$ scan, naive heuristic) with a `ponytail:` comment naming the ceiling and upgrade path.

### Not Lazy About
- **Understanding the problem**: Read it fully and trace the real flow before picking a rung.
- **Input validation at trust boundaries**: Validate strictly with Pydantic models at API boundaries; reject malformed payloads early.
- **Error handling that prevents data loss**: Ensure transactional database writes and safe task retry semantics.
- **Security**: Guard API keys (`X-API-Key`), sign outbound webhooks with HMAC-SHA256, sanitize raw inputs.
- **Edge cases & hardware calibration**: Timeout handling, service unreachability, connection pooling, and payload limits (50MB).
- **Runnable verification**: Non-trivial logic leaves **ONE** runnable check behind — the smallest thing that fails if the logic breaks (an assert-based demo/self-check or one small test file; no unnecessary fixtures). Trivial one-liners need no test.

---

## 3. Technology Stack & Installed Services

| Role | Technology | Current Version / Spec |
| :--- | :--- | :--- |
| **Language** | Python | 3.13 / 3.11+ compatible |
| **API Framework** | FastAPI + Uvicorn | `fastapi 0.141.1`, `uvicorn 0.52.0` |
| **Configuration** | Pydantic Settings | `pydantic 2.13.5`, `pydantic-settings` |
| **Task Queue & Broker** | Celery + Redis | `celery 5.6.3`, `redis 8.1.0` |
| **Relational Database** | PostgreSQL + SQLAlchemy | `sqlalchemy 2.0.52`, `psycopg2-binary 2.9.12` / `asyncpg` |
| **Database Migrations** | Alembic | `alembic 1.19.1` |
| **Vector Database** | Qdrant | `qdrant-client 1.19.0`, Cosine distance, 384-dim |
| **Embedding Model** | Sentence-Transformers | `sentence-transformers 6.0.1` (`all-MiniLM-L6-v2`) |
| **Tokenization & Chunking** | tiktoken + BeautifulSoup4 | `tiktoken 0.12.0` (`cl100k_base`), `beautifulsoup4 4.15.0` |
| **HTTP & Webhooks** | HTTPX | `httpx 0.28.1` |
| **Containerization** | Docker & Docker Compose | Docker Desktop v28.3+, Compose v2.39+ |

---

## 4. Production Requirements Specification

*(Derived from Project Specification: `1a-data-ingestion-rag.docx`)*

### Requirement 1: Data Extraction from Corporate Sources
- **Sources**: Email, Messaging (Slack/Teams), Ticketing (Jira/Zendesk), Wiki (Confluence/Notion).
- **Metadata Preservation**: Preserve `source_type`, `author`, `timestamp`, and `source_document_id`.
- **Fault Tolerance**: Retry transient source connection failures up to 3 times with exponential backoff before marking failed.

### Requirement 2: Data Transformation & Normalization
- **HTML & Markup Stripping**: Clean HTML with BeautifulSoup, strip markdown syntax and proprietary tags.
- **Normalized Schema**: Produce a `NormalizedDocument` with valid non-empty `title`, `body_text`, `metadata`, and `source_reference`.
- **Deduplication Key**: Compute SHA-256 `raw_content_hash` for content-change detection.
- **Multimodal Extraction**: Extract image references, alt-text, captions, and context.

### Requirement 3: Asynchronous Celery Processing
- **Queue Priority**: 3 dedicated queues (`high_priority`, `default`, `low_priority`). FIFO processing within each priority.
- **Worker Reliability**: `task_acks_late=True`, `worker_prefetch_multiplier=1`.
- **Stage Lifecycle**: Track exact state transitions in PostgreSQL: `queued` $\rightarrow$ `extracting` $\rightarrow$ `transforming` $\rightarrow$ `chunking` $\rightarrow$ `embedding` $\rightarrow$ `indexing` $\rightarrow$ `completed` (or `failed`).
- **Retries**: Up to 3 retries on task failure with backoff ($5 \times 2^{\text{attempt}}$ seconds).
- **Event Notification**: Emit completion or terminal failure event to Webhook Service.

### Requirement 4: Token-Aware Document Chunking
- **Tokenizer**: Use `tiktoken` with encoding `cl100k_base`.
- **Config**: Default chunk size = 512 tokens, chunk overlap = 50 tokens (configurable).
- **Sentence Integrity**: Never split mid-sentence. Identify sentence boundaries before slicing window.
- **Positional Metadata**: Attach `chunk_id`, parent `document_id`, `chunk_index`, `total_chunks`, `char_offset`, and `token_count`.
- **Short Documents**: Documents $< \text{chunk\_size}$ emit exactly one chunk containing all content.
- **Image Metadata**: Chunks derived from image captions/alt-text marked with `modality=IMAGE_DERIVED`.

### Requirement 5: Embedding Generation Pipeline
- **Model**: `sentence-transformers` with `all-MiniLM-L6-v2` (384-dimensional output).
- **Batching**: Process in batches of up to 32 chunks for maximum GPU/CPU throughput.
- **Normalization**: Enforce L2 unit-length normalization ($\|\mathbf{v}\|_2 = 1.0$) on all vectors.
- **Fault Tolerance**: If a batch fails, fall back to per-chunk generation. Skip irrecoverable chunks without aborting the entire batch.

### Requirement 6: Qdrant Vector Storage & Indexing
- **Collection Configuration**: Cosine distance, vector size 384.
- **Payload Indexing**: Maintain payload indices on `metadata.source_type`, `document_id`, `metadata.timestamp`, and `modality`.
- **Idempotent Re-ingestion**: Deleting all existing vectors matching `document_id` before upserting new vectors.
- **Write Retries**: Retry transient Qdrant write errors up to 3 times.

### Requirement 7: Unified Semantic Search API
- **Endpoint**: `POST /api/v1/search`
- **Request Parameters**: Query text, optional filters (`source_type`, `date_range`, `document_id`), and `top_k` (default 10, max 100).
- **Response**: Ranked chunk list with `chunk_text`, `relevance_score`, `document_id`, `source_metadata`, `chunk_index`, `total_chunks`, `modality`.
- **SLA & Resilience**: Sub-2s response under normal load; return `503 Service Unavailable` with `Retry-After: 30` if Qdrant is offline.

### Requirement 8: Webhook Dispatch & Signing
- **Endpoints**: `POST /api/v1/webhooks`, `GET /api/v1/webhooks`, `DELETE /api/v1/webhooks/{id}`.
- **Events**: `document.created`, `document.updated`, `document.deleted`, `indexing.completed`, `indexing.failed`.
- **Security**: Compute `HMAC-SHA256` signature using subscriber's shared secret; deliver via `X-Webhook-Signature` header.
- **Backoff & Circuit Breaker**: 5 retries with exponential backoff (`1s`, `2s`, `4s`, `8s`, `16s`). Mark subscriber `unhealthy` if all retries fail.

### Requirement 9: Relational Metadata Persistence
- **Models**: `DocumentRecord`, `ChunkDBRecord`, `TaskRecord`, `WebhookSubscriberRecord`, `WebhookDeliveryLog`.
- **Deduplication Constraint**: `UniqueConstraint("source_type", "source_document_id")`.
- **Re-ingestion**: Re-submissions update existing row and re-trigger pipeline.
- **Referential Integrity**: Cascading relationships between documents, chunks, and task records.

### Requirement 10: Multi-Modal Content Support
- Extract image tags, alt-text, captions, and surrounding paragraph context into processable chunks.
- Modality tagging (`TEXT` vs. `IMAGE_DERIVED`) preserved from chunking to vector store.

### Requirement 11: Ingestion API & Auth
- **Endpoint**: `POST /api/v1/documents`
- **Authentication**: `X-API-Key` validated against configured keys (HTTP 401 on unauthorized).
- **Payload Validation**: Pydantic `DocumentSubmissionRequest` validation (HTTP 422 on error).
- **Payload Limit**: Enforce 50MB maximum request size (HTTP 413 on payload too large).
- **Async Acknowledgment**: Return HTTP 202 with `task_id` and `status_url`.
- **Status Endpoint**: `GET /api/v1/tasks/{task_id}` for polling ETL stage progress.

---

## 5. Architecture & Data Flow

```
[Corporate Sources]
 (Email, Wiki, Ticket, Chat)
          │  POST /api/v1/documents (Auth + 50MB Limit + Schema Validation)
          ▼
┌────────────────────────────────────────────────────────┐
│ FastAPI Ingestion API                                  │
│ - Check duplicate/re-ingest via (source_type, doc_id)  │
│ - Enqueue Celery Task with priority                    │
│ - Return HTTP 202 Accepted {task_id, status_url}       │
└──────────────────────────┬─────────────────────────────┘
                           │ Task ID & Payload
                           ▼
┌────────────────────────────────────────────────────────┐
│ Redis Broker (Queues: high_priority, default, low)     │
└──────────────────────────┬─────────────────────────────┘
                           │ Worker consumes task
                           ▼
┌────────────────────────────────────────────────────────┐
│ Celery ETL Worker (Pipeline Stages)                    │
│                                                        │
│ 1. Extraction: Fetch raw source content & metadata     │
│ 2. Transformation: Clean HTML/Markdown, hash content   │
│ 3. Chunking: Token-based (512/50), preserve sentences  │
│ 4. Embedding: Batch 32, all-MiniLM-L6-v2, L2 normalize│
│ 5. Indexing: Replace old points & upsert into Qdrant   │
└────────────┬─────────────────────────────┬─────────────┘
             │ State updates               │ Persist points
             ▼                             ▼
┌──────────────────────────┐  ┌──────────────────────────┐
│ PostgreSQL Store         │  │ Qdrant Vector DB         │
│ - documents, chunks      │  │ - 384-dim unit vectors   │
│ - task status & history  │  │ - Payload filters        │
│ - webhook subscribers    │  └────────────┬─────────────┘
└────────────┬─────────────┘               │ Semantic Query
             │ Trigger event               ▼
             ▼                ┌──────────────────────────┐
┌──────────────────────────┐  │ FastAPI Search API       │
│ Webhook Dispatcher       │  │ (POST /api/v1/search)    │
│ - HMAC-SHA256 signature  │  └──────────────────────────┘
│ - 5 retries with backoff │
└──────────────────────────┘
```

---

## 6. Project Directory Layout

```text
data-ingestion-pipeline/
├── specs.md                    # Detailed specifications, requirements, and architecture
├── Dockerfile                  # Production container definition
├── docker-compose.yml          # Multi-service setup (app, worker, redis, qdrant, postgres)
├── requirements.txt            # Pinned dependencies
├── alembic.ini                 # DB migration configuration
│
├── src/
│   └── rag/
│       ├── __init__.py
│       │
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py     # Pydantic BaseSettings (env vars, defaults)
│       │
│       ├── models/
│       │   ├── __init__.py
│       │   ├── schemas.py      # Enums (SourceType, ContentModality, WebhookEventType)
│       │   ├── documents.py    # Core internal models (DocumentMetadata, NormalizedDocument, ChunkRecord)
│       │   └── api.py          # Request/Response schemas (DocumentSubmissionRequest, SearchRequest)
│       │
│       ├── db/
│       │   ├── __init__.py
│       │   ├── session.py      # SQLAlchemy async/sync session engine
│       │   └── models.py       # ORM definitions (DocumentRecord, ChunkDBRecord, TaskRecord, etc.)
│       │
│       ├── services/
│       │   ├── __init__.py
│       │   ├── extraction.py   # Source extractors
│       │   ├── transformation.py # Cleaning, HTML/markdown stripping, content hashing
│       │   ├── chunking.py     # Sentence-boundary preserving tokenizer
│       │   ├── embedding.py    # Sentence-transformers batch embedder & L2 normalizer
│       │   ├── vector_store.py # Qdrant client, collection setup, search & upsert
│       │   ├── task_service.py # Task status tracking & state machine persistence
│       │   └── webhook_service.py # Outbound HTTP dispatcher with HMAC signatures
│       │
│       ├── api/
│       │   ├── __init__.py
│       │   ├── app.py          # FastAPI application factory, middleware, exception handlers
│       │   ├── auth.py         # API Key verification dependency
│       │   ├── ingestion.py    # Ingestion & task polling routes
│       │   ├── search.py       # Semantic search route
│       │   └── webhooks.py     # Webhook subscriber CRUD routes
│       │
│       └── workers/
│           ├── __init__.py
│           ├── celery_app.py   # Celery worker initialization & queue configuration
│           └── tasks.py        # Main ETL pipeline task chaining
│
├── alembic/                    # Database migration scripts
│   ├── env.py
│   └── versions/
│
└── tests/                      # Validation checks
    ├── __init__.py
    ├── test_schemas.py         # Schema & enum validation tests
    ├── test_models.py          # Pydantic model serialization tests
    ├── test_chunking.py        # Chunk size & boundary tests
    └── test_search.py          # Query & ranking tests
```

---

## 7. Execution Roadmap (Tasks & Waves)

```mermaid
graph TD
    Wave0[Wave 0: 1.1 Config & Structure] --> Wave1[Wave 1: 1.2 Models & 1.3 DB]
    Wave1 --> Wave2[Wave 2: 1.4 Tests & 2.1 Celery App]
    Wave2 --> Wave3[Wave 3: 2.2 Task Service & 2.3 Extraction]
    Wave3 --> Wave4[Wave 4: 3.1 Transformation]
    Wave4 --> Wave5[Wave 5: 3.3 Chunking Engine]
    Wave5 --> Wave6[Wave 6: 5.1 Embedding Pipeline]
    Wave6 --> Wave7[Wave 7: 5.3 Qdrant Vector Store]
    Wave7 --> Wave8[Wave 8: 6.1 ETL Celery Task]
    Wave8 --> Wave9[Wave 9: 7.1 Auth & 7.2 Ingestion API]
    Wave9 --> Wave10[Wave 10: 7.3 Status Endpoints & 8.1 Search API]
    Wave10 --> Wave11[Wave 11: 10.1 Webhook Mgmt & 10.2 Dispatcher]
    Wave11 --> Wave12[Wave 12: 11.1 Multimodal & 11.2 Deduplication]
    Wave12 --> Wave13[Wave 13: 12.1 App Wiring & 12.2 Docker Compose]
```

### Wave Breakdown
- **Wave 0 (Task 1.1)**: BaseSettings configuration ([src/rag/config/settings.py](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/src/rag/config/settings.py)), Docker & Compose skeletons.
- **Wave 1 (Task 1.2, 1.3)**: Pydantic schemas, ORM models, PostgreSQL session factory, and Alembic initialization.
- **Wave 2 (Task 1.4, 2.1)**: Model unit tests; Celery application configuration with Redis priority queues.
- **Wave 3 (Task 2.2, 2.3)**: Task status tracking service and source extraction engine with exponential backoff.
- **Wave 4 (Task 3.1)**: Transformation service (HTML/markdown stripping via BeautifulSoup, SHA-256 hash).
- **Wave 5 (Task 3.3)**: Chunking engine with `tiktoken` sentence-boundary preservation.
- **Wave 6 (Task 5.1)**: Sentence-transformers batch embedding pipeline with unit vector normalization.
- **Wave 7 (Task 5.3)**: Qdrant vector store service (collection init, payload indexes, upsert & re-ingest replacement).
- **Wave 8 (Task 6.1)**: End-to-end ETL worker task chaining all stages.
- **Wave 9 (Task 7.1, 7.2)**: `X-API-Key` auth dependency, 50MB request cap, document ingestion endpoint returning HTTP 202.
- **Wave 10 (Task 7.3, 8.1)**: Task status polling route and unified semantic search route with filter support.
- **Wave 11 (Task 10.1, 10.2)**: Webhook subscriber CRUD and background HMAC dispatch service.
- **Wave 12 (Task 11.1, 11.2)**: Multi-modal image reference handling and content-hash re-ingestion deduplication.
- **Wave 13 (Task 12.1, 12.2, 12.3)**: Final FastAPI wiring, Docker Compose orchestration, and end-to-end integration verification.
