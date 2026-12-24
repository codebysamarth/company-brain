# Architecture

Enterprise RAG Data Ingestion Pipeline ("Service 1A"). Spec: `specs.md`. Execution paths: `docs/FLOW.md`. Boundaries that must hold: `docs/CONSTRAINTS.md`.

```
client --X-API-Key--> FastAPI (api/) --enqueue--> Redis --> Celery worker (workers/tasks.py)
                         |  \--search--> Qdrant                 |
                         v                                      v
                    PostgreSQL <------------ state/chunks ------+--> Qdrant (child points: dense 384-dim + BM25 sparse)
                         |                                      |
                         +--webhook events--> Redis low_priority --> deliver_webhook --HMAC POST--> subscribers

team 1-B --X-API-Key--> *.trycloudflare.com --> cloudflared --> public_app :8100 (search, /health, /onboard) --> Qdrant
```

| Package | Role |
| :--- | :--- |
| `src/rag/api/` | HTTP: `ingestion.py` (documents submit/get/delete, tasks), `search.py`, `webhooks.py` (register/list/unregister), `visualizer.py` (demo, no auth), `auth.py`, `app.py` (wiring, static dashboard, `/health`), `connect.py` (managers' onboarding links and OAuth installs), `public_app.py` (search, `/health` and the manager onboarding pages: the one app the Cloudflare tunnel exposes, :8100) |
| `src/rag/workers/` | `celery_app.py` (3 priority queues, acks_late, prefetch 1), `tasks.py` (Celery adapter: extract, `index_document`, stage reporting, retry, completion/failure webhooks, `deliver_webhook`; plus collection creation and the sync sweep on `worker_ready`, and `sync_sources`, run by Celery beat every `SOURCE_SYNC_INTERVAL_HOURS`) |
| `src/rag/connectors/` | API clients for real sources: `slack`, `email_imap`, `files` turn a source into `DocumentSubmissionRequest`s; `sync` POSTs the configured ones to `/api/v1/documents` (used by `scripts/sync_sources.py` and the scheduled task) |
| `src/rag/services/` | `indexing` (the pipeline: normalize -> parent/child chunk -> parent chunk rows -> embed children -> points for one registered row; the only writer of chunks and points, used by the worker and the visualizer, plus `reembed_all` for embedding-model migrations into a new collection), `retrieval` (query time: hybrid dense + BM25 child candidates -> cross-encoder rerank -> one result per parent; both search endpoints use it), `webhook_service` (subscribers, HMAC signing, `emit` -> delivery log rows -> async delivery with 1/2/4/8/16 s retries, then unhealthy), `image_analysis` (OCR of image references: fenced fetch + RapidOCR, called at TRANSFORMING), `task_service` (the document lifecycle: the only writer of task stage and document status, moved together), `document_service` (content-hash dedup, the only creator and deleter of document rows, the Postgres -> Qdrant sync sweep), and the stage modules `extraction`, `transformation`, `chunking`, `embedding`, `vector_store` |
| `src/rag/models/` | All shared types: `schemas.py` enums, `documents.py` pipeline models, `api.py` request/response |
| `src/rag/db/` | SQLAlchemy models and sessions. Migrations in `alembic/` (`0002` makes `raw_content_hash` unique) |
| `simulation/` | Separate sandbox app that generates fake corporate data shaped like `DocumentSubmissionRequest` |
| `experiments/` | Offline retrieval experiments (not deployed): frozen dataset + gold labels, a harness that reuses the `src/rag` stages with per-config Qdrant local indexes, one folder per experiment. Results: `docs/EXPERIMENTS.md` |

Stores: PostgreSQL = documents, chunks (the **parent** chunks), tasks, webhook subscribers and delivery logs (the source of truth). Qdrant collection `corporate_knowledge_bge_small_hybrid_v1` (one collection per embedding model and point layout; `corporate_knowledge_bge_small_en_v1_5` and `corporate_knowledge` are kept only as rollbacks) = one point per **child** chunk with a `dense` and a `bm25` sparse vector, payload `chunk_text` (parent), `embedded_text` (header + child), keyed by `document_id` = the Postgres UUID. Redis = broker and result backend.
Runtime: `docker compose` runs postgres, redis, qdrant, app (:8000) and celery-worker (with embedded beat, `-B`, for the scheduled source sync).

Status: Sprints 1-6 done, every requirement of the 1A spec built (`project_details/implementation_plan/current_status.md`). Retrieval = experiment D, deployed 2026-10-22.

## Retrieval architecture: Experiment D (deployed 2026-10-22)

The design that measured best in EXP-001 (`docs/EXPERIMENTS.md`), built into `src/rag`. A replay of the deployed code over the frozen 144-question set (`experiments/p_production/run.py`) reproduces D_full: MRR 0.9405 vs 0.9407, R@5 97.9 = 97.9, evidence in a 2000-token context 99.2 vs 100 (one question, L16, at rank 13 instead of 10).

```
INGEST (services/indexing, per document)
  extract -> normalize (+ TransformationService.sections: split at heading paragraphs; HTML = one section)
          -> image_analysis.analyze: OCR (RapidOCR, CPU) of each image ref; data: URIs inline, http(s) only from
             IMAGE_FETCH_ALLOWED_HOSTS (SSRF guard); a failed image is skipped, never the document
     |
     v
  parents: each section split into TokenChunker windows <= CHUNK_SIZE (512) cl100k tokens, no overlap
           -> Postgres chunk rows {doc_id}_chunk_{n}; documents.chunk_count = parents      (what a reader gets)
     |
     v
  children: CHILD_CHUNK_SIZE 128 / CHILD_CHUNK_OVERLAP 16 bge tokens inside one parent, ids {parent}_c{j}
            (image refs: "Image | Caption | Context | Text in image (OCR) | URL" text, windowed like a section,
             IMAGE_DERIVED). Never truncated by the 512-token embedder.
     |
     v
  contextual header on each child:  "<title> > <section heading> | <source_type> | <date>\n<child text>"
     |
     +--> dense:  bge-small-en-v1.5 (384-dim) ------------------------------> Qdrant vector "dense"
     +--> sparse: BM25 TF weights (k1 1.2, b 0.75; ids like INC-9481 kept whole) -> vector "bm25" (IDF modifier)

QUERY (services/retrieval.search)
  query --embed_query (bge instruction)--> dense top max(top_k, 30) --+
  query --BM25 terms----------------------> sparse top max(top_k, 30) -+--> RRF fusion (k=60)
          (filters applied to BOTH)                                    v
                     cross-encoder rerank of the top RERANK_CANDIDATES (10) children by embedded_text (0-1 score)
                     the rest follow in fusion order with relevance_score 0.0
                                                                       v
                     each parent once, at its best child's rank -> top_k results whose chunk_text is the parent
```

| Component | Contribution (EXP-001 ablations) | Without it |
|---|---|---|
| Parent/child split | small children match narrow questions; parents restore surrounding context | C vs B0: evidence-in-context 85.3 -> 95.3 |
| Contextual header | names the document and section inside each child's vector and keywords | 100 -> 96.1, MRR 0.941 -> 0.902 |
| BM25 hybrid | exact ids, versions and terms; look-alike documents | 100 -> 93.8, R@10 98.6 -> 91.4 (largest contribution) |
| Rerank | ordering and the abstention signal, not coverage | MRR 0.941 -> 0.873 |
| Model-tokenizer sizing | 0 truncated vectors (B0 truncated 13/540) | silent tail loss |

Live (38-question harness): top-1 document 38/38, top-1 answer chunk 37/38, MRR 0.980; search p50 ~0.35 s (was 1.66 s).

Not built from the target design: ACL filtering (no `acl` in the API's metadata; the experiment filtered on it) and the context-budget assembly (that belongs to the answering service, not ingestion).

**Known weakness:** staleness. D ranks an outdated version above the current one in 7 of 13 versioned questions (B0: 3/13), the one pre-registered gate it failed. Experiment F (docs/EXPERIMENTS.md §8: version metadata, freshness-aware rerank) is the fix. Rollback: set `QDRANT_COLLECTION_NAME` back to `corporate_knowledge_bge_small_en_v1_5` **and** revert the code (the old collection has the flat layout).
