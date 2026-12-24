# RAG Ingestion Simulation Sandbox

A simulated corporate data estate (email, Slack, ticketing — with images)
backed by PostgreSQL, used as sandbox test input for the Data Ingestion &
RAG subsystem described in `1a-data-ingestion-rag`. Generates realistic,
topically-coherent multimodal documents, serves them through APIs shaped
like the real source systems, and exposes output endpoints that hand
ready-to-ingest documents to the real pipeline (or a built-in mock of it).

**Full docs:** see `USAGE_GUIDE.docx` (how to run and use it) and
`DESIGN_REASONING.md` (why it's built this way) delivered alongside this
project. This README is just the fast path.

## Quick start

```bash
cp .env.example .env      # defaults work as-is for local/docker use
docker compose up --build
```

Then open **http://localhost:8000** for the control dashboard.
API docs (Swagger UI): **http://localhost:8000/docs**.

Default API key (change it in `.env` before anything but local testing):
`sandbox-local-key`, sent as the `X-API-Key` header.

## What's in here

- `app/models.py` — PostgreSQL schema (SQLAlchemy): personas, email,
  Slack, tickets, shared media assets, simulation config, export/chaos logs.
- `app/generators/` — Faker + Pillow based content generators.
- `app/routers/email_api.py` / `slack_api.py` / `tickets_api.py` —
  simulated source systems (what a real extraction connector would hit).
- `app/routers/control.py` — the dashboard's control plane (generate,
  configure cadence/volume/images/chaos, reset).
- `app/normalize.py` + `app/routers/bridge_api.py` — converts records into
  `DocumentSubmissionRequest` (matching the real Ingestion_Service schema
  exactly) and exposes `/bridge/pending` (pull) and `/bridge/export-batch`
  (push) as the pipeline's output endpoints.
- `app/routers/mock_ingestion.py` — optional stub of the real ingestion
  API, so the whole loop works standalone.
- `static/dashboard.html` — the control interface.

## Minimal manual smoke test

```bash
KEY=sandbox-local-key
curl -X POST localhost:8000/control/email/generate -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" -d '{"count":5,"include_images":true}'
curl localhost:8000/bridge/pending -H "X-API-Key: $KEY"
curl -X POST localhost:8000/bridge/export-batch -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" -d '{}'
curl localhost:8000/mock-ingestion/inbox
```
