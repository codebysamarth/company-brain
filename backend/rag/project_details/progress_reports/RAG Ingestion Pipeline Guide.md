1. [What it is](#overview)
2. [Architecture](#architecture)
3. [Ingestion pipeline](#ingest)
4. [Chunks and images](#chunks)
5. [Search](#search)
6. [Reliability](#reliability)
7. [Where data lives](#data)
8. [API reference](#api)
9. [Start it](#run)
10. [Demo script](#demo)
11. [Tests and numbers](#proof)
12. [Limits and choices](#limits)

# Enterprise RAG Data Ingestion Pipeline

Service 1A. Takes emails, chat messages, tickets and wiki pages, cleans them, reads the text in their images, cuts them into chunks, embeds them, and makes them searchable in under a second. This page explains how every part works and gives you a step-by-step demo.

**198**automated tests passing

**27 / 27**design-doc properties tested

**42 / 42**live end-to-end checks

**37 / 38**eval questions answered at rank 1

**134 / 134**words read by OCR on test images

## What it is

A company's knowledge is spread across email, Slack-style messages, a ticket system and a wiki. Other services (the "RAG" side, which answers questions with an LLM) need one place to search all of it. This service is that place: you **push** a document to its API, and a background worker turns it into searchable pieces.

It has two halves:

- **Write path (ingestion).** `POST /api/v1/documents` accepts a document and answers at once (202). A Celery worker then runs six stages: extract, transform (including OCR on images), chunk, embed, index. Progress is visible at `GET /api/v1/tasks/{id}`.
- **Read path (search).** `POST /api/v1/search` takes a question and returns the best matching passages, with filters by source, date and document.

Stack: Python, FastAPI, Celery + Redis, PostgreSQL (metadata), Qdrant (vectors), sentence-transformers (`BAAI/bge-small-en-v1.5` embeddings, MiniLM cross-encoder reranker), RapidOCR (text in images).

## Architecture

The API never does the heavy work. It records the document and task in PostgreSQL, puts a task on a Redis queue and answers 202. The worker does the stages and writes chunks (PostgreSQL) and vectors (Qdrant). Search reads Qdrant directly from the API (dashed).

### Code map

| Folder / file | Job |
| --- | --- |
| `src/rag/api/` | `app.py` (startup: creates the Qdrant collection, pre-warms models), `ingestion.py` (documents, tasks, delete), `search.py`, `webhooks.py`, `auth.py` (API key, 50 MB limit), `visualizer.py` (dashboard endpoints) |
| `src/rag/workers/` | `celery_app.py` (3 priority queues, prefetch 1, late ack), `tasks.py` (the pipeline task, retries, webhook delivery task) |
| `src/rag/services/` | One module per job: `extraction`, `transformation`, `image_analysis` (OCR), `chunking`, `embedding`, `vector_store`, `indexing` (runs the stages in order), `retrieval` (search), `task_service` (task + document status), `document_service` (dedup, delete), `webhook_service` |
| `src/rag/models/` | Typed data shapes: API requests/responses (`api.py`), pipeline records (`documents.py`), enums such as `TaskStage` (`schemas.py`) |
| `src/rag/db/`, `alembic/` | SQLAlchemy tables and the 3 migrations |
| `static/pipeline_visualisation.html` | The 9-step demo dashboard served at `/` |
| `simulation/` | A separate app that generates fake company email, chat and tickets (with images) and sends them to this service |
| `tests/` | Unit, API and worker tests, `tests/properties/` (the 27 properties), `tests/search_accuracy/` (live eval) |

## Ingestion pipeline

Every stage change is written to `tasks.status_history` with a timestamp, and `documents.status` moves with it in the same commit. Polling `GET /api/v1/tasks/{id}` shows the live stage.

### Step by step

1. **Accept (API, under 500 ms).** Validate the JSON (422 if a field is missing or the content is blank). Compute a SHA-256 hash of the cleaned text. If the same text was already stored, from any source, answer `200 duplicate` and queue nothing. Otherwise create or update the document row (one row per `source_type` + `source_document_id`), create a task, and queue it on `high_priority` when `metadata.priority` is `"high"`, else `default`.
2. **Extract.** Each source has its own parser that pulls author, timestamp, title and attachments from the source's own field names (an email's `from`, a ticket's `requester`). Fields sent at the top level win.
3. **Transform.** Strip HTML tags, markdown syntax and scripts; split the text into sections at headings; collect image references from the body and from `metadata.images`. Then `image_analysis` runs OCR on each image (details below).
4. **Chunk.** Each section is cut into *parents* (up to 512 tokens, cut only between sentences). Each parent is cut into *children* (128 tokens, 16 overlap). Parents go to the `chunks` table.
5. **Embed.** Each child, prefixed with a header like `Travel Policy > Meals | wiki | 2026-03-01`, becomes a 384-number unit vector. If one chunk fails, only that chunk is skipped.
6. **Index.** Old points for this document are deleted, new ones written (each with a dense vector and a BM25 keyword vector), and the task only completes once Qdrant's count for the document matches.

## Chunks and images

### Why parents and children

A small chunk matches a narrow question precisely, but it is too little text to answer from. A big chunk has the context but its vector is an average of many topics. So the system **matches on children** (128 tokens) and **returns their parent** (512 tokens). Measured on 144 questions, this lifted "the answer text is in what we return" from 85.3% to 100%.

Ids show the relation: parent `{document_id}_chunk_3`, its children `{document_id}_chunk_3_c0`, `_c1`, and so on. One parent row in PostgreSQL, several points in Qdrant.

### How images are analysed

An image reference can come from markdown (`![caption](url "alt")`), wiki syntax (`![[file.png|alt]]`), HTML `<img>`, or the structured `metadata.images` list (alt, caption, surrounding context).

1. **Get the pixels.** A `data:image/...;base64` URI is decoded inline. An `http(s)` URL is fetched only if its host is in `IMAGE_FETCH_ALLOWED_HOSTS` (default: localhost, 127.0.0.1, host.docker.internal), with no redirects, an `image/*` content type, at most 10 MB and a 10 s timeout. An unreachable host is retried 3 times with backoff. Why the allowlist: the URL comes from whoever submits the document, and an open fetch would let them make the worker call internal services.
2. **Read the text.** RapidOCR (PaddleOCR models on onnxruntime, CPU only) reads each line; lines with confidence under 0.5 are dropped.
3. **Make chunks.** The image becomes text like `Image: whiteboard photo | Caption: ... | Text in image: MARIGOLD 71977 | URL: ...`, cut into windows like any section and tagged `image_derived`. It is embedded with the same model, so a normal text query finds it.
4. **If anything fails** (bad host, not an image, OCR error) the image is skipped and logged; its alt text and caption still make a chunk, and the document still indexes.

On the 31 images the simulation generates, OCR read every word of every title (134 of 134). It costs about 5 seconds of CPU per image during ingestion.

## Search

Dense search finds passages with the same meaning; BM25 finds exact terms and ids such as `INC-9481` that embeddings blur. Filters (source type, date range, document id) apply to both sides. If Qdrant is down the API answers 503 with `Retry-After: 30`.

Each result carries `chunk_text` (the parent), `relevance_score` (the cross-encoder's 0-1 score), `document_id`, `source_metadata`, `chunk_index`, `total_chunks` and `modality` (`text` or `image_derived`). Search takes about 0.35-0.6 s on CPU; the requirement is under 2 s.

## Reliability rules

#### Retries

A temporary failure puts the task back in `queued` with the reason in `tasks.error`, retried after 5, 10 and 20 s. Bad input fails at once.

#### Duplicates

Same text from any source is stored once (unique hash). Same source id with new text replaces the old chunks and vectors.

#### Order

Each priority queue is first-in, first-out: prefetch 1 and late acknowledgement, so a crashed worker's task goes back to the queue.

#### Delete

Qdrant first, then PostgreSQL (cascade). 409 while a document is mid-ingest, 503 if Qdrant is down. Rows deleted by hand in SQL are cleaned from Qdrant at the next worker start.

#### Webhooks

Subscribers get `document.created/updated/deleted` and `indexing.completed/failed`, signed with HMAC-SHA256 in `X-Webhook-Signature`. Retries at 1, 2, 4, 8, 16 s, then the subscriber is marked unhealthy. A webhook problem never fails ingestion.

#### Security

Every ingestion, search and webhook endpoint needs `X-API-Key` (401 otherwise). Bodies over 50 MB get 413, chunked uploads included. The demo dashboard endpoints are open by design: close them before a real deployment.

## Where data lives

| Store | What | Look at it |
| --- | --- | --- |
| PostgreSQL `documents` | One row per source document: source type and id, title, content hash, status, chunk count | `docker exec -it rag-postgres psql -U postgres -d rag_db` |
| PostgreSQL `tasks` | Stage, error, `status_history` (every stage with a timestamp) |  |
| PostgreSQL `chunks` | Parent chunk text, index, token count, modality |  |
| PostgreSQL `webhook_*` | Subscribers (url, events, secret, healthy) and one delivery log row per attempt |  |
| Qdrant `corporate_knowledge_bge_small_hybrid_v1` | One point per child: `dense` (384-d) + `bm25` vectors; payload has the parent text, child text, ids, metadata, modality | [localhost:6333/dashboard](http://localhost:6333/dashboard) |
| Redis | The three task queues and Celery results | `docker exec -it rag-redis redis-cli LLEN default` |

## API reference

Base URL `http://localhost:8000`. Header `X-API-Key: default-dev-key`. Interactive docs at [/docs](http://localhost:8000/docs).

| Method and path | Does | Answers |
| --- | --- | --- |
| `GET /health` | Liveness | 200 |
| `POST /api/v1/documents` | Submit a document | 202 task_id + status_url; 200 duplicate; 422 invalid; 401; 413 |
| `GET /api/v1/tasks/{task_id}` | Task status | `status` (queued, processing, completed, failed), `stage`, `error`, history |
| `GET /api/v1/documents/{document_id}` | Document status and chunk count | 200, 404 |
| `DELETE /api/v1/documents/{source_type}/{source_document_id}` | Remove from both stores | 200 with counts, 404, 409, 503 |
| `POST /api/v1/search` | Search with optional `source_type`, `document_id`, `date_from`, `date_to`, `top_k` (1-100) | 200 results; 503 + Retry-After |
| `POST / GET / DELETE /api/v1/webhooks` | Manage subscribers | 201, 200, 204 |
| `/api/v1/visualize/*` | Dashboard: process, search, Qdrant status, DB tables (no key) | 200 |

### Submit body

```
{
  "source_type": "wiki",                 // email | messaging | ticketing | wiki
  "source_document_id": "travel-policy",
  "title": "Travel Policy",              // optional
  "author": "hr@corp.com",               // optional
  "timestamp": "2026-10-01T09:00:00Z",   // optional
  "content": "# Travel Policy\n\nMeals are reimbursed up to 60 USD per day.",
  "metadata": {"priority": "high"}       // optional; "high" uses the fast queue
}
```

## Start it

Two ways. **Use way A for the demo.** It is what all the verified numbers on this page come from, and it needs less memory: the full Docker stack loads the models in two containers, and on this laptop startup was stopped for lack of memory.

### A. Infrastructure in Docker, app from the venv (recommended)

From the repo root, in PowerShell or Git Bash:

```
Copy# 1. Postgres, Redis, Qdrant (already up if you never stopped them)
docker start rag-postgres rag-redis rag-qdrant

# 2. Tables (safe to repeat)
.venv/Scripts/alembic.exe upgrade head

# 3. Terminal 1: the API (answers after about a minute, while models load)
.venv/Scripts/python.exe -m uvicorn src.rag.api.app:app --port 8000

# 4. Terminal 2: the worker
.venv/Scripts/celery.exe -A src.rag.workers.celery_app worker -l INFO -Q high_priority,default,low_priority -P solo
```

Ready when `http://localhost:8000/health` shows `{"status":"healthy"}` and the worker log says `ready`.

### B. Everything in Docker

```
Copydocker compose up -d --build     # migrate runs first, then app + worker
docker compose ps -a              # rag-migrate should show "Exited (0)"
curl.exe http://localhost:8000/health
```

Stop way A's API first (both use port 8000). Status: the images build; full startup is not yet verified because the laptop ran out of memory. Close heavy apps first.

## Demo script (about 15 minutes)

1. #### Show the system is up

   Open [/health](http://localhost:8000/health), [/docs](http://localhost:8000/docs) and the [Qdrant dashboard](http://localhost:6333/dashboard).

   Four services: an API that accepts documents, a worker that processes them, PostgreSQL for metadata and Qdrant for vectors, with Redis as the queue between them.
2. #### Walk the pipeline dashboard

   Open [localhost:8000/](http://localhost:8000/). Pick a sample (Wiki, Email or Ticket), then step through the 9 cards with the arrow keys: *Input Document, Clean & Deduplicate, Chunking, Embedding, How the Chunks Relate, Indexed in Qdrant, Metadata in PostgreSQL, Live Pipeline (Celery Worker), Semantic Search*.

   On Chunking: parents are what we return, children are what we match. On Embedding: each child becomes 384 numbers of unit length. On Live Pipeline: the same document goes through the real queue and worker, and you can watch each stage.
3. #### Submit a document through the API

   In [/docs](http://localhost:8000/docs), click Authorize, enter `default-dev-key`, then *POST /api/v1/documents* → Try it out, with the body from [the API section](#api). Copy the `task_id`, run *GET /api/v1/tasks/{task_id}* a few times.

   The API answered in milliseconds with 202; the work happens in the background. The history shows every stage in order with timestamps.
4. #### Show deduplication and validation

   Send the same body again: `200 duplicate`, nothing queued. Send it with `"content": ""`: `422`. Remove the API key: `401`.
5. #### Search

   *POST /api/v1/search* with `{"query": "how much can I spend on food when travelling", "top_k": 3}`. Then add `"source_type": "email"` to show filtering.

   The words in the question don't match the document ("food" vs "meals"); the dense vectors match on meaning, BM25 catches exact terms, and a cross-encoder reorders the top 10.
6. #### Image analysis (OCR)

   Run the end-to-end check, which also posts an image whose only text is drawn in pixels:

   ```
   Copy.venv/Scripts/python.exe scripts/smoke_e2e.py http://127.0.0.1:8000
   ```

   Point at the two lines `PASS image text read by OCR into an image_derived chunk` and `PASS search finds the text written on the image`, then show the chunk in PostgreSQL:

   ```
   Copydocker exec rag-postgres psql -U postgres -d rag_db -c "select left(text, 120) from chunks where modality='image_derived' order by id desc limit 3"
   ```

   The word MARIGOLD and the number only exist inside the picture. OCR read them, they became a chunk tagged image_derived, and normal text search finds it.
7. #### Resilience: break Qdrant

   ```
   Copydocker stop rag-qdrant     # now search → 503 with Retry-After: 30
                              # a document submitted now goes back to "queued" with the error saved
   docker start rag-qdrant    # the retry finishes it: status "completed"
   ```

   Or run `scripts/smoke_e2e.py http://127.0.0.1:8000 --outage`, which does this and checks it.
8. #### Show the tests

   ```
   Copy.venv/Scripts/python.exe -m pytest -q                      # 198 tests, about 2 minutes
   .venv/Scripts/python.exe -m pytest tests/properties -q     # the 27 design-doc properties
   ```

   Property tests generate hundreds of random inputs per rule, for example "no chunk is ever bigger than the limit". That is how we found a real chunking bug that normal examples missed.
9. #### Optional: realistic company data

   The simulation app generates email, chat and tickets with images and sends them in. Run it on port 8001 (the API uses 8000):

   ```
   Copycd simulation
   $env:SIM_PUBLIC_BASE_URL="http://localhost:8001"
   $env:SIM_INGESTION_TARGET_URL="http://localhost:8000/api/v1/documents"
   $env:SIM_INGESTION_API_KEY="default-dev-key"
   ..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001
   # then POST http://localhost:8001/bridge/export-batch
   ```

   This round trip has not been rehearsed yet: try it once before the demo.

## Tests and numbers

| Check | Result | Where |
| --- | --- | --- |
| Unit, API, worker and property tests | 198 passed | `pytest -q` |
| 27 correctness properties (hypothesis, 25 random cases each) | 17 tests, all pass | `tests/properties/` |
| Live end-to-end: ingest, history, dedup, delete, sync, search, filters, OCR, latency | 42 / 42 | `scripts/smoke_e2e.py` |
| Search eval (38 questions) | top-1 answer 37/38, top-1 document 38/38, MRR 0.980 | `docs/ACCURACY.md` |
| OCR on simulation images | 134 / 134 words, about 5 s per image | `docs/FEATURES.md` FEAT-010 |
| FIFO order (live) | 8 / 8 tasks started in submit order | `docs/HANDOVER.md` |
| Search latency | p50 0.35-0.56 s, p95 under 0.8 s (limit 2 s) | smoke output |
| Docker | images build; startup not verified | out of memory on this laptop |

## Limits and deliberate choices

### Where we differ from the spec, and why

- **Embedding model.** The spec names `all-MiniLM-L6-v2`, which reads only 256 word pieces, so half of every 512-token chunk was ignored. We use `bge-small-en-v1.5`: same 384 dimensions, 512-token window.
- **Chunking.** The spec says flat 512-token chunks with 50 overlap. We use 512-token parents and 128-token children, measured better (85.3% → 100% answer coverage). The flat chunker with overlap still exists and is tested.
- **Search.** The spec says vector similarity. We add BM25 and a reranker: rank-1 accuracy went from 31 to 37 of 38. `relevance_score` is the reranker's probability, not cosine.
- **Webhook retries** run as delayed Celery tasks, not sleeps inside the worker, so a dead subscriber never blocks ingestion.

### Known limits

- OCR only reads text. A photo with no text gets only its alt text and caption.
- OCR costs about 5 s of CPU per image at ingestion.
- Documents ingested before the OCR and chunk-overlap fixes keep their old chunks until deleted and re-sent.
- The dashboard endpoints (`/api/v1/visualize/*`) have no API key.
- An unhealthy webhook subscriber can only be re-enabled by registering it again.
- Search can rank an older version of a fact above a newer one (7 of 13 stale-first cases; a freshness boost is planned).

### Glossary

| **Embedding** | A list of 384 numbers that represents a text's meaning; similar meanings give close vectors. |
| --- | --- |
| **BM25** | Classic keyword scoring: rewards rare words that appear in both query and text. |
| **RRF** | Reciprocal rank fusion: merges two ranked lists by adding 1 / (60 + rank) from each. |
| **Cross-encoder** | A model that reads the query and a passage together and scores how well they match. Slower but sharper than comparing vectors. |
| **OCR** | Optical character recognition: reading text out of an image. |
| **Property test** | A test that states a rule ("every chunk fits the limit") and checks it on many generated inputs. |