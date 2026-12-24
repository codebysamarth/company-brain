# Master Schedule & Sprint Plan (September – October 2026)
## Enterprise RAG Data Ingestion Pipeline (Team 1A)

> **Core Objective**: Deliver a production-ready, feature-complete, fully tested pipeline by **November 1, 2026** so the team can freeze the codebase and focus exclusively on university exams throughout November, followed by the executive Enterprise Demo presentation in **December 2026**.

---

## 1. Executive Summary & Key Milestones

```
+--------------------------------------------------------------------------------------------------+
| SEPTEMBER 2026 (Weeks 1 - 4)        OCTOBER 2026 (Weeks 5 - 8)        NOVEMBER 2026   DECEMBER   |
| Core Engine & Storage              API, Integration & Hardening      EXAM FREEZE     DEMO       |
|                                                                                                  |
| [W1] -> [W2] -> [W3] -> [W4] ----> [W5] -> [W6] -> [W7] -> [W8] ---> [Study/Exams] -> [Showcase] |
|                                                               ^                                  |
|                                                      NOV 1 CODE FREEZE                           |
+--------------------------------------------------------------------------------------------------+
```

| Milestone | Target Date | Focus Area | Deliverable Status |
| :--- | :--- | :--- | :--- |
| **M1: Foundation Ready** | Sep 13, 2026 | Config, Pydantic Schemas, DB Models | Schemas & DB migrations passing |
| **M2: Async Ingestion Base** | Sep 20, 2026 | Celery App, Redis Queues, Extractors | Workers consuming extraction tasks |
| **M3: Transformation & Chunking** | Sep 27, 2026 | HTML/Markdown Stripping, Token Chunking | Checkpoint A: Unit tests pass |
| **M4: Embeddings & Vector DB** | Oct 04, 2026 | Sentence-Transformers & Qdrant Client | 384-dim vectors indexed in Qdrant |
| **M5: End-to-End Ingestion API** | Oct 11, 2026 | FastAPI Ingestion & Task Polling | `POST /api/v1/documents` returns 202 |
| **M6: Search API & Webhooks** | Oct 18, 2026 | Semantic Search & HMAC Dispatch | `POST /api/v1/search` sub-2s SLA |
| **M7: Multi-Modal & Docker Stack** | Oct 25, 2026 | Image references, Deduplication, Compose | Full 5-service Docker Compose up |
| **M8: Final Hardening & Freeze** | **Nov 01, 2026** | E2E Integration, Demo Datasets, Release | **CODE FREEZE — v1.0.0 Tagged** |
| **Academic Break** | Nov 02 - Nov 30 | University Examinations | Zero code edits / No pipeline changes |
| **Enterprise Demo** | December 2026 | Live Multi-Agent Presentation & Deck | Live working demo to faculty/panel |

---

## 2. Sprint Calendar & Weekly Breakdown

### Sprint 1: Foundation, Schemas & Database Setup
**Calendar**: Monday Sep 7 – Sunday Sep 13, 2026  
**Primary Goal**: Establish core configuration, Pydantic contracts, SQLAlchemy ORM models, and Alembic migrations.

* **Tasks to Execute**:
  - **Task 1.1**: `src/rag/config/settings.py` (BaseSettings with env overrides), update `requirements.txt` (`pydantic-settings`).
  - **Task 1.2**: `src/rag/models/schemas.py` (Enums: `SourceType`, `ContentModality`, `WebhookEventType`, `TaskStage`) and `src/rag/models/documents.py` (`NormalizedDocument`, `ChunkRecord`).
  - **Task 1.3**: `src/rag/db/models.py` (`DocumentRecord`, `ChunkDBRecord`, `TaskRecord`, `WebhookSubscriberRecord`, `WebhookDeliveryLog`) & `src/rag/db/session.py`.
  - **Task 1.4**: Alembic setup (`alembic init alembic`, generate initial revision, test schema creation).
* **Verification & Test**:
  - Run `pytest tests/test_schemas.py tests/test_models.py` — ensure 100% passing.
  - Verify PostgreSQL connection and table creation via Alembic upgrade.
* **Sprint 1 Exit Criteria**: All foundational types compile and database tables migrate cleanly.

---

### Sprint 2: Celery Infrastructure & Extraction Engine
**Calendar**: Monday Sep 14 – Sunday Sep 20, 2026  
**Primary Goal**: Set up asynchronous task processing via Celery/Redis and source extractors.

* **Tasks to Execute**:
  - **Task 2.1**: `src/rag/workers/celery_app.py` — Configure 3 priority queues (`high_priority`, `default`, `low_priority`), `task_acks_late=True`, `worker_prefetch_multiplier=1`.
  - **Task 2.2**: `src/rag/services/task_service.py` — Implement task state machine (`queued` -> `extracting` -> `transforming` -> `chunking` -> `embedding` -> `indexing` -> `completed`/`failed`) and persist to PostgreSQL.
  - **Task 2.3**: `src/rag/services/extraction.py` — Extract raw text & metadata for Email, Messaging, Ticketing, and Wiki formats; include 3-attempt exponential backoff.
* **Verification & Test**:
  - Unit tests for task state transitions and extractor formatting.
  - Celery ping test against local Redis broker.
* **Sprint 2 Exit Criteria**: Celery worker runs, connects to Redis, and successfully executes sample extraction jobs with DB status tracking.

---

### Sprint 3: Transformation, Cleaning & Chunking Engine
**Calendar**: Monday Sep 21 – Sunday Sep 27, 2026  
**Primary Goal**: HTML/Markdown cleaning, SHA-256 content hashing, and sentence-boundary preserving chunking.

* **Tasks to Execute**:
  - **Task 3.1**: `src/rag/services/transformation.py` — BeautifulSoup HTML stripping, Markdown cleaning, SHA-256 `raw_content_hash` computation, image reference extraction.
  - **Task 3.3**: `src/rag/services/chunking.py` — `tiktoken` (`cl100k_base`) chunking with 512-token target, 50-token overlap, strict sentence boundary preservation, positional metadata (`chunk_index`, `total_chunks`, `char_offset`).
  - **Phase 4 (Checkpoint A)**: Consolidate tests across Phases 1–3.
* **Verification & Test**:
  - Test chunking with long documents (verify no mid-sentence cuts).
  - Test short documents (< 512 tokens emit exactly 1 chunk).
  - Test HTML stripping on malformed inputs.
* **Sprint 3 Exit Criteria**: Checkpoint A green: Transformation and chunking unit tests pass with zero regressions.

---

### Sprint 4: Vector Store & Embedding Pipeline
**Calendar**: Monday Sep 28 – Sunday Oct 4, 2026  
**Primary Goal**: Sentence-Transformers batch embedding and Qdrant vector database integration.

* **Tasks to Execute**:
  - **Task 5.1**: `src/rag/services/embedding.py` — `sentence-transformers` (`all-MiniLM-L6-v2`), 384-dimensional output, batch size up to 32, L2 unit-norm enforcement ($\|\mathbf{v}\|_2 = 1.0$), batch fallback to per-chunk on error.
  - **Task 5.3**: `src/rag/services/vector_store.py` — Qdrant collection initialization (Cosine distance, 384 dim), payload indexing on `source_type`, `document_id`, `timestamp`, `modality`; upsert and idempotent document replacement (delete before insert).
* **Verification & Test**:
  - Test embedding dimension == 384 and norm == 1.0 ± 1e-5.
  - Test Qdrant upsert and filter search in local test instance or mocked container.
* **Sprint 4 Exit Criteria**: Verified ability to embed batches of text and retrieve ranked vectors from Qdrant.

---

### Sprint 5: Full ETL Wire-Up & Ingestion API
**Calendar**: Monday Oct 5 – Sunday Oct 11, 2026  
**Primary Goal**: Connect Celery pipeline end-to-end and expose FastAPI document ingestion endpoints.

* **Tasks to Execute**:
  - **Task 6.1**: `src/rag/workers/tasks.py` — Pipeline task chaining: Extract -> Transform -> Chunk -> Embed -> Index -> Emit event.
  - **Task 7.1**: `src/rag/api/auth.py` — `X-API-Key` validation dependency and 50MB payload size limit middleware.
  - **Task 7.2**: `src/rag/api/ingestion.py` — `POST /api/v1/documents` endpoint returning HTTP 202 Accepted with `task_id` and `status_url`.
  - **Task 7.3**: `src/rag/api/ingestion.py` — `GET /api/v1/tasks/{task_id}` for real-time polling of pipeline progress.
* **Verification & Test**:
  - Submit document via HTTP client -> verify 202 response -> poll status until COMPLETED -> verify vectors in Qdrant and chunks in Postgres.
* **Sprint 5 Exit Criteria**: Full automated asynchronous ingestion path operational from HTTP call to vector persistence.

---

### Sprint 6: Semantic Search API & Webhooks Engine
**Calendar**: Monday Oct 12 – Sunday Oct 18, 2026  
**Primary Goal**: Unified search endpoint for upstream agents and outbound event notifications.

* **Tasks to Execute**:
  - **Task 8.1**: `src/rag/api/search.py` — `POST /api/v1/search` with semantic similarity scoring, top_k ranking (max 100), metadata filtering (`source_type`, `date_range`, `document_id`), and 503 fallback if Qdrant unreachable.
  - **Phase 9 (Checkpoint B)**: Verify all Phase 5–8 tests pass cleanly.
  - **Task 10.1 & 10.2**: `src/rag/services/webhook_service.py` & `src/rag/api/webhooks.py` — Webhook subscriber CRUD, HMAC-SHA256 signature calculation, 5-retry exponential backoff delivery.
* **Verification & Test**:
  - End-to-end query benchmark: verify search responds in < 2 seconds.
  - Verify webhook signature verification and failure circuit breaker.
* **Sprint 6 Exit Criteria**: Search API ready for Team 1b (Multi-Agent Orchestration) integration; webhooks delivering reliable events.

---

### Sprint 7: Multi-Modal Support, Deduplication & Docker Compose
**Calendar**: Monday Oct 19 – Sunday Oct 25, 2026  
**Primary Goal**: Complete image-derived chunk handling, content hash deduplication, and production multi-container orchestration.

* **Tasks to Execute**:
  - **Task 11.1**: Multi-modal extraction: parse image alt-text, captions, surrounding context into chunks with `modality=IMAGE_DERIVED`.
  - **Task 11.2**: Deduplication: detect re-ingested docs via `(source_type, source_document_id)`; short-circuit unchanged docs via `raw_content_hash`; update-and-reindex modified docs.
  - **Task 12.1**: `src/rag/api/app.py` — Final FastAPI application factory, middleware, CORS, and health check.
  - **Task 12.2**: `docker-compose.yml` & `Dockerfile` — Finalize 5 services: `app`, `celery-worker`, `redis`, `qdrant`, `postgres` with healthy dependency order.
* **Verification & Test**:
  - Test submitting identical document twice (verify no duplicate Qdrant points or task churn).
  - Spin up full stack via `docker compose up -d` on clean environment.
* **Sprint 7 Exit Criteria**: 100% of pipeline features working natively inside Docker Compose stack.

---

### Sprint 8: System Hardening, Demo Data & Code Freeze
**Calendar**: Monday Oct 26 – Saturday Oct 31, 2026  
**Primary Goal**: End-to-end regression testing, enterprise mock datasets, benchmark validation, and official code freeze.

* **Tasks to Execute**:
  - **Task 13.1**: Comprehensive automated smoke test suite (Phase 13 Checkpoint).
  - **Enterprise Demo Dataset Preparation**: Pre-load realistic corporate data (20 emails, 15 Jira tickets, 10 Slack transcripts, 5 Confluence wiki articles with diagrams/images).
  - **Documentation & Runbooks**: Finalize API documentation (Swagger/OpenAPI), deployment runbook, and team integration guide.
  - **Tag Release v1.0.0**: Freeze `main` branch on **November 1, 2026**.
* **Sprint 8 Exit Criteria**: Zero open critical bugs, all tests green, demo environment validated, codebase locked.

---

## 3. Academic Pause & Exam Window (November 2026)

* **Duration**: November 1 – November 30, 2026
* **Policy**: **STRICT CODE FREEZE**
  - No new feature development.
  - No architecture changes or dependency upgrades.
  - The repository remains completely stable and untouched while team members prepare for and complete semester examinations.

---

## 4. Enterprise Demo Showcase (December 2026)

* **Target Audience**: Capstone Evaluation Panel, Faculty Mentors, Industry Stakeholders.
* **Demo Assets**:
  1. **Automated Slide Deck**: Generated via `progress_reports/generate_progress_reports.py` (Enterprise Tech Blue theme, 16:9 widescreen).
  2. **Live Ingestion Showcase**: Real-time submission of heterogeneous documents (email, chat, ticketing, wiki) displaying Celery async progress and state transitions.
  3. **Live Semantic Search Showcase**: Running natural language queries with metadata filters demonstrating sub-second response times and accurate chunk attribution.
  4. **Multi-Agent Interoperability**: Live demonstration of Team 1b (Orchestrator) and Team 1c (Interface) consuming Service 1A APIs.

---

## 5. Risk Management & Scope Fallback Matrix

To guarantee completion before November 1, non-critical items can be streamlined if time constraints arise:

| Component | Full Specification | Fallback Option (If Pressed for Time) | Impact on Demo |
| :--- | :--- | :--- | :--- |
| **Multi-Modal Chunking** | Deep surrounding context extraction | Parse alt-text & caption directly as text chunks | Minimal / Unnoticeable |
| **Property Tests (Hypothesis)** | 27 mathematical invariants | Focused deterministic unit & integration tests | None (Internal validation only) |
| **Webhook Retry Circuit** | Full exponential backoff + health state | Standard 3-retry delivery loop | None for standard demo flow |
| **Corpus Volume** | 10,000+ synthetic documents | 100 curated representative corporate documents | Zero impact on demo quality |

---

## 6. Daily / Weekly Team Operating Cadence

- **Monday Morning**: Sprint planning & task lock-in for the week.
- **Wednesday Evening**: Mid-sprint sanity check (integration & test pass).
- **Friday Evening**: Code review, merge to `main`, run automated test suite.
- **Saturday**: Weekly progress deck update via `generate_progress_reports.py`.
- **Sunday**: Rest / Buffer day for spillover tasks.
