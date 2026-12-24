# Enterprise RAG Data Ingestion Pipeline

Ingests email, messaging, ticketing and wiki documents, cleans and chunks them, embeds them with sentence-transformers (`BAAI/bge-small-en-v1.5`, 384-d) and indexes them into Qdrant, with PostgreSQL as the metadata store.

## Run the project manually

Run from the repo root. Docker Desktop must be running.

**1. Start the infrastructure** (Postgres, Redis, Qdrant)
```bash
docker compose up -d postgres redis qdrant
```
If the containers already exist: `docker start rag-postgres rag-redis rag-qdrant`.

**2. Apply database migrations** (first time, or after schema changes)
```bash
.venv/Scripts/alembic.exe upgrade head
```

**3. Start the API** (terminal 1; models load in the background, so it takes about a minute to answer)
```bash
.venv/Scripts/python.exe -m uvicorn src.rag.api.app:app --reload --port 8000
```

**4. Start the Celery worker** (terminal 2; needed for the "Live Pipeline" card)
```bash
.venv/Scripts/celery.exe -A src.rag.workers.celery_app worker -l INFO -Q high_priority,default,low_priority -P solo
```

**5. Open**
- Pipeline dashboard: http://localhost:8000/
- API docs: http://localhost:8000/docs
- Qdrant dashboard: http://localhost:6333/dashboard (collection: `corporate_knowledge_bge_small_en_v1_5`)

API key for the Live and Search cards: `default-dev-key`.

**Everything in Docker instead:** `docker compose up --build` starts Postgres, Redis, Qdrant, the API and the worker. Don't run it together with step 3, since both use port 8000.

**Stop:** Ctrl+C in the two terminals, then `docker compose stop`.

## Tests

```bash
.venv/Scripts/python.exe -m pytest -q
```
No external services are needed (SQLite in memory and in-memory Qdrant). It takes about 2 minutes.

## More

See ARCHITECTURE.md for the architecture overview and `docs/HANDOVER.md` for the current project state.
