# Implementation Plan — Enterprise RAG Data Ingestion Pipeline (1A)

> **Source of Truth**: `project_details/1a-data-ingestion-rag.docx`  
> **Master Sprint Plan**: [SPRINT_WISE_IMPLEMENTATION_PLAN.md](file:///c:/AAYUSH/5_College/Projects/data-ingestion-pipeline/project_details/implementation_plan/SPRINT_WISE_IMPLEMENTATION_PLAN.md)  
> **Execution Window**: September 7 – October 31, 2026 (8 Weekly Sprints)  
> **Hard Deadline**: **November 1, 2026** (Code Freeze for College Exams)  
> **Enterprise Demo Showcase**: December 2026  
> **Status**: Ready for Execution.

---

## Quick Reference

| Phase | Group | Tasks | Description |
| :---: | :--- | :--- | :--- |
| 1 | Foundation | 1.1 to 1.4 | Config, schemas, ORM models, Alembic |
| 2 | Celery Infrastructure | 2.1 to 2.3 | Celery app, task tracking, extraction |
| 3 | ETL Core | 3.1 to 3.3 | Transformation, chunking engine |
| 4 | Checkpoint A | — | All Phase 1-3 tests must pass |
| 5 | Embedding & Vector Store | 5.1 to 5.3 | Embedding pipeline, Qdrant service |
| 6 | ETL Wire-Up | 6.1 | Full pipeline Celery task |
| 7 | Ingestion API | 7.1 to 7.3 | Auth, document submission, status |
| 8 | Search API | 8.1 | Semantic search endpoint |
| 9 | Checkpoint B | — | All Phase 5-8 tests must pass |
| 10 | Webhooks | 10.1 to 10.2 | Subscriber management, dispatch |
| 11 | Multimodal & Dedup | 11.1 to 11.2 | Image-derived content, deduplication |
| 12 | Integration & Docker | 12.1 to 12.2 | FastAPI wiring, Docker Compose |
| 13 | Final Checkpoint | — | End-to-end validation |

**Tasks marked `*` are optional** — can be skipped for faster MVP delivery.

---

## Phase 1 — Foundation (Config, Models, Database)

### Task 1.1 — Project Structure & Configuration

**Requirements**: 3.1, 11.1

**Files to create/modify:**

| File | Action | What |
| :--- | :--- | :--- |
| `src/rag/config/settings.py` | IMPLEMENT | Pydantic BaseSettings class |
| `requirements.txt` | MODIFY | Add pydantic-settings |
| `Dockerfile` | IMPLEMENT | Multi-stage Python image |
| `docker-compose.yml` | IMPLEMENT | 5-service compose definition |

**settings.py required fields (all from spec):**

```
REDIS_URL: str               # e.g. redis://redis:6379/0
POSTGRES_DSN: str            # e.g. postgresql+psycopg2://...
QDRANT_HOST: str             # e.g. qdrant
QDRANT_PORT: int = 6333
EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
CHUNK_SIZE: int = 512        # tokens (spec default)
CHUNK_OVERLAP: int = 50      # tokens (spec default)
API_KEYS: list[str]          # for X-API-Key auth
```

**docker-compose.yml required services (spec Architecture):**

```
app:           FastAPI on port 8000
celery-worker: same image, celery -A src.rag.workers.celery_app worker
redis:         redis:7-alpine
qdrant:        qdrant/qdrant:latest, port 6333
postgres:      postgres:16-alpine, port 5432, named volume
```

Startup order: postgres -> redis -> qdrant -> app -> celery-worker

---

### Task 1.2 — Pydantic Data Models & Enums

**Requirements**: 2.1, 4.3, 4.4, 7.2, 8.3, 11.1

#### src/rag/models/schemas.py (Enums)

```python
class SourceType(str, Enum):
    EMAIL = "email"
    MESSAGING = "messaging"
    TICKETING = "ticketing"
    WIKI = "wiki"

class ContentModality(str, Enum):
    TEXT = "text"
    IMAGE_DERIVED = "image_derived"

class WebhookEventType(str, Enum):
    DOCUMENT_CREATED = "document.created"
    DOCUMENT_UPDATED = "document.updated"
    DOCUMENT_DELETED = "document.deleted"
    INDEXING_COMPLETED = "indexing.completed"
    INDEXING_FAILED = "indexing.failed"

class TaskStage(str, Enum):
    QUEUED = "queued"
    EXTRACTING = "extracting"
    TRANSFORMING = "transforming"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXING = "indexing"
    COMPLETED = "completed"
    FAILED = "failed"
```

#### src/rag/models/documents.py (Internal Pipeline Models)

```python
class DocumentMetadata(BaseModel):
    source_type: SourceType
    source_document_id: str
    author: str | None
    timestamp: datetime | None
    title: str | None
    extra: dict = {}

class ImageReference(BaseModel):
    url: str | None
    alt_text: str | None
    caption: str | None
    surrounding_context: str | None

class NormalizedDocument(BaseModel):
    document_id: str          # UUID assigned at ingestion
    title: str
    body_text: str
    metadata: DocumentMetadata
    source_reference: str
    raw_content_hash: str     # SHA-256 of original content (req 2)
    image_references: list[ImageReference] = []

class ChunkRecord(BaseModel):
    chunk_id: str             # UUID
    document_id: str
    text: str
    modality: ContentModality
    chunk_index: int
    total_chunks: int
    char_offset: int
    token_count: int

class EmbeddingRecord(BaseModel):
    chunk_id: str
    document_id: str
    vector: list[float]       # 384-dim, L2-normalized
    metadata: DocumentMetadata
    modality: ContentModality
    chunk_index: int
    total_chunks: int
```

#### src/rag/models/api.py (Request/Response Schemas)

```python
class DocumentSubmissionRequest(BaseModel):
    source_type: SourceType
    source_document_id: str
    content: str              # raw document content
    metadata: dict = {}       # author, timestamp, title

class TaskStatusResponse(BaseModel):
    task_id: str
    status: TaskStage
    stage: TaskStage
    error: str | None
    status_url: str
    created_at: datetime
    updated_at: datetime

class SearchRequest(BaseModel):
    query: str
    top_k: int = 10           # max 100 (spec req 7.4)
    source_type: SourceType | None = None
    document_id: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None

class SearchResultItem(BaseModel):
    chunk_text: str
    relevance_score: float
    document_id: str
    source_metadata: dict
    chunk_index: int
    total_chunks: int
    modality: ContentModality

class SearchResponse(BaseModel):
    results: list[SearchResultItem]
    total: int

class WebhookRegistrationRequest(BaseModel):
    url: str
    event_types: list[WebhookEventType]
    secret: str               # subscriber provides secret for HMAC

class WebhookRegistrationResponse(BaseModel):
    subscriber_id: str
    url: str
    event_types: list[WebhookEventType]
    is_healthy: bool

class WebhookPayload(BaseModel):
    event_type: WebhookEventType
    document_id: str
    timestamp: datetime
    processing_status: TaskStage
```

---

### Task 1.3 — SQLAlchemy ORM Models & Alembic Migrations

**Requirements**: 9.1, 9.2, 9.4

#### src/rag/db/models.py ORM Classes

```python
class DocumentRecord(Base):
    __tablename__ = "documents"
    # id UUID PK, source_type, source_document_id, title
    # raw_content_hash (for deduplication), status (TaskStage)
    # chunk_count, created_at, updated_at
    UniqueConstraint("source_type", "source_document_id")  # spec req 9.2

class ChunkDBRecord(Base):
    __tablename__ = "chunks"
    # id UUID PK, document_id FK->documents CASCADE DELETE
    # chunk_index, total_chunks, char_offset, token_count, modality, text

class TaskRecord(Base):
    __tablename__ = "tasks"
    # id UUID PK, document_id FK->documents
    # stage (current TaskStage), status_history JSON list of {stage, ts, error}
    # error, created_at, updated_at

class WebhookSubscriberRecord(Base):
    __tablename__ = "webhook_subscribers"
    # id UUID PK, url, secret_hash (NEVER plain text)
    # event_types JSON list, is_healthy bool default True, created_at

class WebhookDeliveryLog(Base):
    __tablename__ = "webhook_delivery_logs"
    # id UUID PK, subscriber_id FK->webhook_subscribers
    # event_type, document_id, attempts, last_error, delivered, created_at
```

#### src/rag/db/session.py

- SQLAlchemy synchronous engine from settings.POSTGRES_DSN
- get_session() as a FastAPI dependency (yields Session)
- Note: psycopg2-binary is sync-only; upgrade to asyncpg only if explicitly requested

#### Alembic Setup

```bash
alembic init alembic
# edit alembic/env.py: import Base from src.rag.db.models
alembic revision --autogenerate -m "initial_schema"
alembic upgrade head
```

---

### Task 1.4* — Unit Tests: Models & Schema Validation (Optional)

**Requirements**: 2.1, 11.2
Files: tests/test_schemas.py, tests/test_models.py

Tests:
- All enum classes contain all required values from spec
- DocumentSubmissionRequest raises ValidationError on missing required fields
- SearchRequest defaults top_k=10
- ChunkRecord requires all positional metadata fields
- NormalizedDocument rejects empty title or body_text

---

## Phase 2 — Celery Infrastructure & Extraction

### Task 2.1 — Configure Celery Application

**Requirements**: 3.1, 3.2, 3.4
File: src/rag/workers/celery_app.py

```python
app = Celery("rag")
app.config_from_object({
    "broker_url": settings.REDIS_URL,
    "result_backend": settings.REDIS_URL,
    "task_serializer": "json",
    "result_serializer": "json",
    "accept_content": ["json"],
    "task_acks_late": True,           # spec req 3.2
    "worker_prefetch_multiplier": 1,  # spec req 3.2
    "task_default_retry_delay": 5,    # spec req 3.4
    "task_max_retries": 3,            # spec req 3.4
    "task_queues": [
        Queue("high_priority"),
        Queue("default"),
        Queue("low_priority"),
    ],
    "task_default_queue": "default",
})
```

---

### Task 2.2 — Task Status Tracking Service

**Requirements**: 3.3, 11.4
File: src/rag/services/task_service.py

```python
def create_task(document_id: str, db) -> TaskRecord: ...
def update_task_status(task_id: str, stage: TaskStage, error: str | None, db) -> None:
    # Appends {stage, timestamp, error} to status_history JSON field
def get_task_status(task_id: str, db) -> TaskRecord | None: ...
```

---

### Task 2.3 — Extraction Stage

**Requirements**: 1.1, 1.2, 1.3, 1.4, 1.5
File: src/rag/services/extraction.py

```python
def extract_from_source(document_payload: DocumentSubmissionRequest) -> dict:
    """Returns raw content dict preserving all metadata."""
```

| SourceType | Simulated behavior |
| :--- | :--- |
| EMAIL | Extract subject, sender, body from content field |
| MESSAGING | Extract sender, channel, message thread |
| TICKETING | Extract title, description, reporter, status |
| WIKI | Extract page title, body text, last-modified metadata |

- Must preserve: source_type, author, timestamp, source_document_id (spec req 1.3)
- Retry transient errors 3 times with backoff 1s, 2s, 4s (spec req 1.5)
- On all retries exhausted: raise to let Celery task handle

---

### Task 2.4* — Property Test: Extraction Metadata Preservation (Optional)

Property: Any valid input produces output containing source_type, author, timestamp, source_document_id.

---

### Task 2.5* — Property Test: Batch Completion Event Accuracy (Optional)

Property: Completion event count equals successfully ingested document count after a batch.

---

## Phase 3 — Transformation & Chunking

### Task 3.1 — Transformation Stage

**Requirements**: 2.1, 2.2, 2.3, 2.4, 10.1
File: src/rag/services/transformation.py

```python
def transform_document(raw_doc: dict) -> NormalizedDocument: ...
```

Steps (strictly from spec):
1. HTML strip: BeautifulSoup(content, "html.parser").get_text() (req 2.2)
2. Markdown strip: regex-remove #, **, __, [](), triple-backtick patterns
3. Proprietary markup cleanup
4. Image extraction: parse img tags for src, alt; find adjacent figcaption and surrounding paragraph (req 10.1) -> populate image_references
5. SHA-256 hash: hashlib.sha256(raw_content.encode()).hexdigest() (req 2)
6. Validate: raise ValueError if title or body_text is empty after cleaning (req 2.3)
7. Return NormalizedDocument

---

### Task 3.2* — Property Tests: Transformation (Optional)

- Property 3: Always produces valid NormalizedDocument schema
- Property 4: No HTML tags remain in body_text

---

### Task 3.3 — Chunking Engine

**Requirements**: 4.1, 4.2, 4.3, 4.4, 4.5, 10.2
File: src/rag/services/chunking.py

```python
@dataclass
class ChunkConfig:
    chunk_size: int = 512         # tokens, spec default
    chunk_overlap: int = 50       # tokens, spec default
    encoding_name: str = "cl100k_base"

class ChunkingEngine:
    def __init__(self, config: ChunkConfig): ...
    def chunk(self, doc: NormalizedDocument) -> list[ChunkRecord]: ...
```

Algorithm (strictly from spec):
1. Tokenize via tiktoken.get_encoding("cl100k_base")
2. Split text into sentences first to identify boundaries
3. Sliding window advancing by chunk_size - chunk_overlap tokens per step
4. Never split mid-sentence: extend/contract window to nearest sentence boundary
5. Assign per chunk: chunk_id=uuid4(), document_id, chunk_index, total_chunks, char_offset, token_count
6. Short doc edge case: if len(tokens) < chunk_size emit exactly one chunk (req 4.5)
7. Image-derived chunks: for each ImageReference, build alt_text + caption + surrounding_context string, emit ChunkRecord(modality=IMAGE_DERIVED) (req 10.2)

---

### Task 3.4* — Property Tests: Chunking (Optional)

- Property 8: Every chunk token_count <= chunk_size
- Property 9: Chunk boundaries fall on whitespace (sentence boundary)
- Property 10: chunk_index strictly 0 to total_chunks - 1

---

## Phase 4 — Checkpoint A

All tests must pass before Phase 5 begins.
Run: .venv\Scripts\pytest tests/ -v
Stop and fix failures before continuing.

---

## Phase 5 — Embedding Pipeline & Vector Store

### Task 5.1 — Embedding Pipeline

**Requirements**: 5.1, 5.2, 5.3, 5.4, 5.5, 10.3
File: src/rag/services/embedding.py

```python
class EmbeddingPipeline:
    def __init__(self, model_name: str = settings.EMBEDDING_MODEL):
        self.model = SentenceTransformer(model_name)  # all-MiniLM-L6-v2

    def embed(self, chunks: list[ChunkRecord]) -> list[EmbeddingRecord]: ...
```

Implementation:
1. Batch size = 32 (req 5.2)
2. Per batch: model.encode(texts, normalize_embeddings=False) then L2-normalize: v / np.linalg.norm(v) -> unit length 1.0 (req 5.5)
3. Associate: chunk_id, document_id, source metadata, modality, positional fields
4. Fault tolerance (req 5.4): batch fail -> retry chunk-by-chunk; individual fail -> log + skip, continue rest
5. Same model for TEXT and IMAGE_DERIVED chunks (req 10.3)

---

### Task 5.2* — Property Tests: Embedding (Optional)

- Property 11: No batch exceeds 32 chunks
- Property 12: np.linalg.norm(vector) approximately 1.0 for all vectors
- Property 13: Batch failure does not halt other chunks

---

### Task 5.3 — Qdrant Vector Store Service

**Requirements**: 6.1, 6.2, 6.3, 6.4, 6.5
File: src/rag/services/vector_store.py

```python
class VectorStoreService:
    def __init__(self, host: str, port: int):
        self.client = QdrantClient(host=host, port=port)

    def ensure_collection(self) -> None: ...
    def store_embeddings(self, document_id: str, embeddings: list[EmbeddingRecord]) -> None: ...
    def search(self, query_vector: list[float], top_k: int, filters: dict) -> list[SearchResultItem]: ...
```

ensure_collection():
- VectorParams(size=384, distance=Distance.COSINE) (req 6.1)
- Payload indices (req 6.2): KEYWORD on metadata.source_type, document_id, modality; DATETIME on metadata.timestamp

store_embeddings():
1. Delete all existing points for document_id before upsert (req 6.3 idempotency)
2. Upsert points with payload: document_id, chunk_id, chunk_index, total_chunks, modality, source_metadata
3. Retry on failure up to 3 times (req 6.4)
4. Confirm indexing via client.get_collection() before returning (req 6.5)

search():
- Build Filter from source_type, document_id, timestamp range
- client.query_points(limit=min(top_k, 100)) (req 7.4)
- Return list[SearchResultItem]

---

### Task 5.4* — Property Test: Re-ingestion Replacement (Optional)

Property 14: Querying by document_id after re-ingestion returns only new points.

---

## Phase 6 — ETL Pipeline Task

### Task 6.1 — Main ETL Celery Task

**Requirements**: 3.1, 3.3, 3.4, 3.5
File: src/rag/workers/tasks.py

```python
@celery_app.task(bind=True, max_retries=3, queue="default")
def ingest_document(self, task_id: str, document_payload: dict) -> None: ...
```

Stage chain (spec req 3.3 lifecycle):

```
update_task_status(EXTRACTING) -> extract_from_source()
update_task_status(TRANSFORMING) -> transform_document()
update_task_status(CHUNKING) -> ChunkingEngine.chunk() + persist ChunkDBRecords to PostgreSQL
update_task_status(EMBEDDING) -> EmbeddingPipeline.embed()
update_task_status(INDEXING) -> VectorStoreService.store_embeddings() + update chunk_count
update_task_status(COMPLETED) + emit webhook indexing.completed
```

On failure (req 3.4):

```python
except Exception as exc:
    delay = 5 * (2 ** self.request.retries)  # 5x2^attempt seconds
    raise self.retry(exc=exc, countdown=delay)
# After max_retries:
update_task_status(FAILED, error=str(exc))
emit webhook: indexing.failed
```

---

### Task 6.2* — Property Tests: Task Processing (Optional)

- Property 5: Stage transitions are strictly ordered
- Property 6: Always-failing task exhausts exactly 3 retries
- Property 7: COMPLETED and FAILED each emit exactly one webhook

---

## Phase 7 — Ingestion API

### Task 7.1 — API Key Authentication

**Requirements**: 11.6
File: src/rag/api/auth.py

```python
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_api_key(key: str = Security(api_key_header)) -> str:
    if key not in settings.API_KEYS:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return key
```

---

### Task 7.2 — Document Submission Endpoint

**Requirements**: 11.1, 11.2, 11.3, 11.5, 9.2, 9.3
File: src/rag/api/ingestion.py
Route: POST /api/v1/documents

Logic:
1. Pydantic auto-validates DocumentSubmissionRequest -> 422 on failure (req 11.2)
2. 50MB size limit enforced by middleware in app.py -> 413 on exceed (req 11.5)
3. verify_api_key dependency -> 401 if unauthorized (req 11.6)
4. Lookup (source_type, source_document_id) in DB:
   - New doc: create DocumentRecord + TaskRecord + enqueue ingest_document.apply_async()
   - Re-submission: compare raw_content_hash; same hash -> 200 no reprocess; different hash -> update record + re-enqueue (req 9.3)
5. Return 202 Accepted with {task_id, status_url} (req 11.3)

---

### Task 7.3 — Status & Metadata Endpoints

**Requirements**: 11.4, 9.1

- GET /api/v1/tasks/{task_id} -> TaskStatusResponse
- GET /api/v1/documents/{document_id} -> document metadata from DocumentRecord

---

### Task 7.4* — Property Tests: Ingestion API (Optional)

- Property 23: Missing source_type -> 422
- Property 24: Valid submission -> 202 with UUID task_id and valid status_url
- Property 25: No X-API-Key -> 401

---

## Phase 8 — Search API

### Task 8.1 — Semantic Search Endpoint

**Requirements**: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6
File: src/rag/api/search.py
Route: POST /api/v1/search

Logic:
1. verify_api_key
2. Validate SearchRequest
3. Embed query with same EmbeddingPipeline model used at ingestion
4. top_k = min(request.top_k, 100) (req 7.4)
5. VectorStoreService.search(query_vector, top_k, filters) with optional source_type, document_id, date_from/date_to (req 7.3)
6. Return SearchResponse with fields: chunk_text, relevance_score, document_id, source_metadata, chunk_index, total_chunks, modality (req 7.2)
7. Qdrant unavailable -> 503 + Retry-After: 30 header (req 7.6)
8. SLA target: under 2s under under 100 concurrent requests (req 7.5, operational target)

---

### Task 8.2* — Property Tests: Search API (Optional)

- Property 15: len(results) <= top_k
- Property 16: All required fields present in every result
- Property 17: source_type filter returns only matching chunks
- Property 18: Mocked Qdrant failure -> 503 with Retry-After: 30

---

## Phase 9 — Checkpoint B

All tests must pass before Phase 10 begins.
Run: .venv\Scripts\pytest tests/ -v

---

## Phase 10 — Webhook Notification System

### Task 10.1 — Webhook Subscriber Management

**Requirements**: 8.1, 8.2
File: src/rag/api/webhooks.py

| Method | Path | Action |
| :--- | :--- | :--- |
| POST | /api/v1/webhooks | Register subscriber |
| GET | /api/v1/webhooks | List subscribers |
| DELETE | /api/v1/webhooks/{subscriber_id} | Deregister |

- Accept WebhookRegistrationRequest: url, event_types, secret
- Hash secret before storing (never persist plain text)
- Return WebhookRegistrationResponse with assigned subscriber_id

---

### Task 10.2 — Webhook Dispatch Service

**Requirements**: 8.1, 8.3, 8.4, 8.5, 8.6
File: src/rag/services/webhook_service.py

```python
class WebhookService:
    def dispatch(self, event_type: WebhookEventType, document_id: str,
                 processing_status: TaskStage, db) -> None: ...
```

Implementation:
1. Query WebhookSubscriberRecord where is_healthy=True and event_type matches
2. Per subscriber:
   - Build WebhookPayload with event_type, document_id, timestamp, processing_status
   - HMAC-SHA256: hmac.new(secret, payload_json, hashlib.sha256).hexdigest() -> X-Webhook-Signature: sha256=... (req 8.6)
   - POST to URL, timeout=10s (req 8.4)
   - Retry schedule: 1s, 2s, 4s, 8s, 16s (5 retries, req 8.4)
   - Non-2xx or timeout = failure, retry
3. All retries exhausted: subscriber.is_healthy = False + log to WebhookDeliveryLog (req 8.5)

---

### Task 10.3* — Property Tests: Webhooks (Optional)

- Property 19: Every payload has event_type, document_id, timestamp, processing_status
- Property 20: HMAC signature verifies correctly with the shared secret
- Property 21: Always-failing subscriber -> is_healthy=False after exactly 5 retries

---

## Phase 11 — Multi-Modal & Deduplication

### Task 11.1 — Multi-Modal Content Handling

**Requirements**: 10.1, 10.2, 10.3, 10.4

Cross-cutting verification checklist:
- [ ] Extraction populates image_references in raw doc
- [ ] Transformation ImageReference extraction (alt-text, caption, context) feeds NormalizedDocument
- [ ] Chunking emits modality=IMAGE_DERIVED chunks for image references
- [ ] EmbeddingPipeline uses same model for IMAGE_DERIVED chunks
- [ ] ChunkDBRecord.modality persisted in PostgreSQL
- [ ] Qdrant payload includes modality field

---

### Task 11.2 — Document Deduplication & Re-ingestion

**Requirements**: 9.2, 9.3, 6.3

In POST /api/v1/documents, after finding existing doc by (source_type, source_document_id):
- Same raw_content_hash -> return 200 with existing task_id (no reprocessing)
- Different hash -> update DocumentRecord, re-enqueue (Qdrant delete-then-upsert handles vector replacement)

UniqueConstraint("source_type", "source_document_id") on PostgreSQL prevents concurrent duplicates at DB level.

---

### Task 11.3* — Property Tests: Multi-Modal & Deduplication (Optional)

- Property 26: Every image-reference chunk has modality=IMAGE_DERIVED
- Property 22: Two identical submissions produce exactly one DocumentRecord

---

## Phase 12 — Integration Wiring & Docker

### Task 12.1 — Wire FastAPI Application

**Requirements**: 11.1, 11.5
File: src/rag/api/app.py

```python
app = FastAPI(title="RAG Data Ingestion Pipeline")
app.add_middleware(...)              # 50MB request size limit (req 11.5)
app.include_router(ingestion_router, prefix="/api/v1")
app.include_router(search_router, prefix="/api/v1")
app.include_router(webhooks_router, prefix="/api/v1")

@app.get("/health")
def health(): return {"status": "ok"}
```

CORS: Only add if Team 1c integration is explicitly requested.

---

### Task 12.2 — Finalize Docker Compose

**Requirements**: 3.1

| Service | Image | Key Config |
| :--- | :--- | :--- |
| postgres | postgres:16-alpine | volume postgres_data:/var/lib/postgresql/data |
| redis | redis:7-alpine | — |
| qdrant | qdrant/qdrant:latest | port 6333, volume qdrant_data:/qdrant/storage |
| app | ./Dockerfile | depends on postgres, redis, qdrant; port 8000 |
| celery-worker | ./Dockerfile | command override to run celery worker with all 3 queues |

---

### Task 12.3* — Integration Tests: End-to-End (Optional)

- Submit document -> poll until COMPLETED -> search -> verify chunk in results
- Submit + register webhook -> verify POST fired with correct HMAC payload
- Re-submit with different content -> verify old Qdrant points replaced

---

### Task 12.4* — Property Test: FIFO Ordering (Optional)

Property 27: Within same priority queue, tasks consumed in FIFO order.

---

## Phase 13 — Final Checkpoint

All tests pass. Docker Compose starts cleanly. Manual end-to-end smoke test complete.

```
docker compose up -d
POST /api/v1/documents  ->  202 Accepted
GET  /api/v1/tasks/{id} ->  COMPLETED
POST /api/v1/search     ->  ranked results
```

---

## Missing Dependency

pydantic-settings is required for BaseSettings in Pydantic v2 but is NOT in .venv yet.
Must install before Phase 1 begins:

```
.venv\Scripts\pip install pydantic-settings
```

Then add pydantic-settings to requirements.txt.

---

## Task Wave Dependency Graph (from spec)

```
Wave 0:  [1.1]
Wave 1:  [1.2, 1.3]
Wave 2:  [1.4*, 2.1]
Wave 3:  [2.2, 2.3]
Wave 4:  [2.4*, 2.5*, 3.1]
Wave 5:  [3.2*, 3.3]
Wave 6:  [3.4*, 5.1]
Wave 7:  [5.2*, 5.3]
Wave 8:  [5.4*, 6.1]
Wave 9:  [6.2*, 7.1]
Wave 10: [7.2, 7.3]
Wave 11: [7.4*, 8.1]
Wave 12: [8.2*, 10.1]
Wave 13: [10.2]
Wave 14: [10.3*, 11.1]
Wave 15: [11.2]
Wave 16: [11.3*, 12.1]
Wave 17: [12.2]
Wave 18: [12.3*, 12.4*]
```
