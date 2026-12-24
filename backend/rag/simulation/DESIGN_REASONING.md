# Design Reasoning — RAG Ingestion Simulation Sandbox

This document explains *why* the simulation sandbox is built the way it is,
decision by decision. It's meant to be read alongside `USAGE_GUIDE.docx`
(how to run it) and the codebase itself. Every choice below was made
against one goal: make this sandbox genuinely useful for exercising the
Data Ingestion & RAG subsystem described in `1a-data-ingestion-rag`
(FastAPI + Celery + Redis + Qdrant + PostgreSQL, four Document_Source
types, multimodal handling, retries, webhooks) — not just to produce
plausible-looking fake data.

## 1. Why this is a separate database from the pipeline's Metadata Store

The design doc defines a PostgreSQL "Metadata_Store" that belongs to the
ingestion pipeline itself: `documents`, `chunks`, `tasks`,
`webhook_subscribers`. That schema records *what the pipeline did* with a
document (chunk count, processing status, embeddings indexed). This
sandbox's database records something different: *what the simulated
company produced* — emails, Slack messages, tickets, and the people and
images behind them — before any of it has been ingested.

Conflating the two would either force the pipeline's schema to grow
source-simulation concerns it doesn't need in production, or force this
sandbox to depend on internals (Celery task IDs, chunk tables) that belong
to a system it's supposed to be testing from the outside. Keeping them as
two databases, connected only by the `DocumentSubmissionRequest` HTTP
contract, is what lets this sandbox be pointed at a real Team 1a service
later with zero schema coupling.

## 2. Why PostgreSQL, and why this particular schema shape

PostgreSQL was specified directly. Beyond that, the schema is shaped like
a real corporate estate rather than a generic "documents" table:

- `personas` is a shared cast of ~18 simulated employees, referenced by
  every source. This is deliberate: a semantic search / RAG system is
  only meaningfully testable if the same person, project, and incident
  show up coherently across email, Slack, *and* a support ticket. A
  document-per-source model with random unrelated authors per row would
  make it impossible to sanity-check cross-source retrieval quality.
- `email_messages` / `slack_channels` + `slack_messages` /
  `tickets` + `ticket_comments` are separate tables per source, each
  shaped like that source's natural unit (a message, a channel, a ticket
  with a comment thread) rather than forced into one polymorphic
  "generic_document" table. This keeps the simulated source APIs
  (section 4) honest — they return what a real email/Slack/ticketing
  system would actually return.
- `media_assets` is one shared table for every generated image,
  referenced by `email_attachments` / `slack_files` / `ticket_attachments`
  join tables. Images are a cross-cutting concern (any source can carry
  one), so they get one home instead of three duplicated ones.
- `simulation_config`, `export_log`, `chaos_events_log`, and
  `mock_ingestion_received` are the sandbox's own operational tables —
  they exist to make the control dashboard and the pipeline-output
  endpoints possible, not to model a corporate data source.

No Alembic migrations are set up. `Base.metadata.create_all()` runs on
startup instead. For a sandbox whose whole purpose is disposable,
resettable test data (see the dashboard's "Reset simulated data" button),
a migration history has no one to serve — the pipeline's *own* Metadata
Store already carries real migrations per the design doc. Adding a second
migration chain here would be process ceremony with no payoff. If this
sandbox ever needs schema evolution against data operators actually care
about keeping, Alembic is a straightforward add later.

## 3. Why three source-shaped APIs instead of one generic export table

`app/routers/email_api.py`, `slack_api.py`, and `tickets_api.py` mimic the
*shape* of real systems: `GET /sources/email/inbox`, Slack Web API names
like `conversations.history` and `users.info`, and a Zendesk/Jira-style
`GET /sources/tickets/{id}`. This matters because Requirement 1 in the
design doc puts the burden of "extract from a Document_Source" on Team
1a's ETL pipeline — their `extract_from_source()` connector is what should
be under test, and it needs something connector-shaped to call, not a
pre-normalized dump. A generic `/export` endpoint alone would silently
skip over exactly the part of the pipeline (per-source extraction quirks:
HTML in email bodies, Slack markdown and mentions, ticket markdown with
embedded HTML) that Requirement 2 ("strip source-specific formatting
artifacts") exists to test.

The `/bridge/*` endpoints (section 6) exist *in addition to* these, as a
convenience layer — not a replacement.

## 4. Why the persona pool and scenario packs, instead of pure Faker noise

`app/generators/scenarios.py` defines ~16 named topics (RAG pipeline
throughput, Qdrant re-indexing, webhook failures, sprint planning, expense
approvals, onboarding, etc.), about half of which are literally about the
Company Brain ingestion project itself. Each topic is a small bank of real
, semantically related sentences that email/Slack/ticket generators draw
from and recombine.

The reason: the system under test is a *semantic search* pipeline. Random
word-salad content would generate without errors but would make it
impossible to sanity-check that search actually returns relevant chunks
for a relevant query, or that filtering by source_type/date/document_id
returns the right subset. Dogfooding the RAG project's own domain as half
the content also means a reviewer can literally search "webhook retry" or
"Qdrant re-ingestion" against the real pipeline once it's ingested this
data and get a legible answer back.

## 5. Why images are synthesized locally instead of fetched or embedded from stock sources

`app/generators/images.py` renders PNGs with Pillow — fake screenshots
(window chrome + placeholder UI rows), architecture diagrams (boxes and
arrows), bar charts, and solid "photo" cards — rather than pulling real
images from the network. Three reasons:

1. **No external dependency.** The sandbox works fully offline / in CI
   with no network egress and no image licensing to think about.
2. **The point is exercising *handling*, not realism.** Requirement 10 and
   Property 26 care whether the pipeline correctly tags image-derived
   chunks with `modality=IMAGE_DERIVED` and generates alt-text/caption
   /surrounding-context-based embeddings for them — a hand-drawn diagram
   with real, distinct alt-text tests that exactly as well as a stock
   photo would, and it's reproducible.
3. **Determinism for debugging.** A locally rendered image with known
   content ("Diagram: Qdrant re-indexing") makes it trivial to verify, by
   eye, that the right caption ended up on the right chunk.

Each image gets **both** a structured reference (in
`metadata.images[]`, shaped exactly like the design doc's
`ImageReference` model: `url`, `alt_text`, `caption`,
`surrounding_context`) **and** an inline markdown image tag
(`![caption](url "alt")`) appended to `content`. This is deliberate
redundancy: Team 1a's transformation stage might parse the body text for
image markup, or might expect pre-extracted references, or might do both
at different points in development — the sandbox doesn't force a choice.

## 6. Why the bridge supports both PULL and PUSH integration styles

`GET /bridge/pending` (pull) and `POST /bridge/export-batch` (push) do
overlapping jobs on purpose. The brief's own framing — "the ingestion
pipeline works in every twenty-four hours, so it will take all the
simulation data... and feed it into the data ingestion pipeline" —
describes a pull model where Team 1a's own scheduled job reaches into the
sandbox. But since it's unknown whether Team 1a's actual extraction
connectors will be written to poll an HTTP endpoint or to receive
push notifications, the sandbox supports both:

- **Pull**: Team 1a calls `GET /bridge/pending` on whatever cadence it
  wants and gets back `DocumentSubmissionRequest` objects it can POST to
  its own `/api/v1/documents` immediately — this endpoint does not mark
  anything exported, since a read shouldn't have a side effect.
- **Push**: the sandbox's own scheduler (or an on-demand call to
  `POST /bridge/export-batch`) actively POSTs each pending document to a
  configured `target_url`, logs the attempt (`export_log`), and marks the
  source record `exported=true` only on a 2xx response — so a downstream
  outage doesn't silently lose data, it just leaves records pending for
  the next run.

Both read from the same `exported` boolean per source table, so pulling
and pushing can't double-count each other, and re-running either is safe.

## 7. Why `DocumentSubmissionRequest` is mirrored byte-for-byte

`app/schemas.py` defines `DocumentSubmissionRequest` as an exact copy of
the Pydantic model in the design doc's "Ingestion Endpoints" section
(`content`, `source_type`, `metadata: dict`, `source_document_id`,
optional `title`/`author`/`timestamp`). Every value returned by
`/bridge/pending` or posted by `/bridge/export-batch` is that model,
serialized. The payoff: whatever Team 1a's real `POST /api/v1/documents`
looks like when it's implemented, no translation layer is needed between
"what the sandbox hands over" and "what the real endpoint expects" — the
`metadata` dict is deliberately permissive (extra keys like `thread_id`,
`channel`, `status` ride along harmless) so the sandbox can carry richer
source-specific context without breaking the contract.

## 8. Why there's a built-in mock ingestion receiver

`app/routers/mock_ingestion.py` stubs just enough of the real
Ingestion_Service (`POST /api/v1/documents` → 202 + task_id + status_url,
422 on a bad payload, 401 on a bad key) to let the whole loop — generate →
pending/export → "ingest" → verify — be demonstrated and tested with zero
other services running. It is explicitly optional scaffolding: point
`SIM_INGESTION_TARGET_URL` (or the dashboard's "Target ingestion URL"
field) at the real service once it exists, and the mock is simply unused.
It is not a substitute for testing against the real pipeline — it doesn't
chunk, embed, or index anything — it only proves the wire contract holds.

## 9. Why chaos / failure injection is a first-class feature, not an afterthought

Requirement 1.4 in the design doc requires the ETL pipeline to retry an
unreachable source up to 3 times with exponential backoff, and several of
the correctness properties (Property 6, Property 2) depend on failures
actually happening during extraction. A simulator that only ever returns
happy-path 200s can't exercise that code path at all. `app/chaos.py` gives
every source API a configurable `failure_rate` (0–1, set per source from
the dashboard) that, when it fires, injects one of three realistic
failure modes — a timeout, a 503, or a 200 with an unparseable body — and
logs the event (`chaos_events_log`) so it's auditable which requests were
deliberately broken and when, when debugging a retry-logic test run.

## 10. Why the control plane is a single small FastAPI app with APScheduler, not Celery/Redis

The pipeline being tested uses Celery + Redis for its own background
processing — but that's the system under test, not this sandbox. Adding a
second Celery/Redis stack here to generate fake data would be pure
incidental complexity: `simulation_config` already gives every source an
`enabled` flag, cadence, and batch size, and APScheduler's in-process
`BackgroundScheduler` (one interval job per source, re-synced whenever the
dashboard changes a config row) is enough to keep "leave it running and
new documents keep showing up" working with one fewer moving part and one
fewer container in `docker-compose.yml`.

## 11. Why the dashboard is one static HTML file with vanilla JS

`static/dashboard.html` has no build step, no framework, and no bundler —
inline `<style>`/`<script>`, `fetch()` against the same-origin control API,
polling every 5–8s for live counts. For a small internal control panel
whose entire job is "toggle some booleans, drag some sliders, show some
tables," a JS framework and a build pipeline would add real cost (a
`node_modules` tree, a build step in the Dockerfile, another thing that
can go out of sync with the API) for no behavior a hand-written page
doesn't already provide. It was verified end-to-end with a headless
browser (Playwright) during development: authentication, all three
source cards, live config updates, chaos injection, the export/bridge
flow, and the data browser tabs (including image thumbnails) all render
and function correctly.

## 12. Why one document per email / per Slack message, but per-ticket-thread for tickets

`app/normalize.py` treats a single email and a single Slack message as one
document each, but flattens an entire ticket — description plus every
comment — into one document. Emails and Slack messages are each already a
complete, self-contained unit of communication; a ticket without its
replies is usually an incomplete story (the resolution, the actual root
cause, is often in the comments), and that's how a real ticketing
system's export API would hand it over as well. This also means most
generated documents are short enough to land in a single chunk under the
pipeline's default 512-token chunk size (Requirement 4.5's "single chunk"
path), while ticket threads are long enough to regularly exercise real
multi-chunk splitting with overlap (Requirement 4.1).

## 13. Why authentication is split: source APIs open, control/bridge locked

`/sources/*` (the simulated email/Slack/ticket systems) require no API
key; `/control/*`, `/bridge/*`, and the built-in `/mock-ingestion/*`
receiver do, via the same `X-API-Key` header convention the real
Ingestion_Service uses (Requirement 11.6). The reasoning: `/sources/*` is
meant to be hit by an extraction connector exactly the way a real
read-only corporate API would be, and locking it down would just require
Team 1a to configure a key their real connector logic doesn't otherwise
need to think about. `/control/*` and `/bridge/*`, on the other hand, can
mutate state (generate data, push to a real downstream pipeline, wipe the
database) and gate what leaves the sandbox, so they're locked. This is a
sandbox tool, not a production system — the default key
(`sandbox-local-key`) is fine for local/dev use and should be changed via
`SIM_API_KEY` / `SIM_INGESTION_API_KEY` before this is ever exposed beyond
localhost or a private network.

## 14. Why only email, Slack, and ticketing (not wiki)

The design doc's `Document_Source` enum includes a fourth type, `wiki`.
The brief for this sandbox names three sources explicitly (email
simulation, Slack simulation, ticket database simulation), so that's what
was built. The schema and normalization layer don't assume exactly three,
though: adding a `wiki_pages` table, a `wiki_api.py` router, and a
`wiki_to_document()` normalizer follows the same pattern as the other
three sources and would be additive, not a redesign.

## 15. What wasn't built, on purpose

- **No automated test suite (pytest).** The sandbox was instead verified
  with real, manual end-to-end runs against a live PostgreSQL instance
  during development: generation for all three sources, every source API,
  media serving, chaos injection (all three failure modes observed),
  live scheduler-driven background generation, the full
  generate → `/bridge/pending` → `/bridge/export-batch` →
  mock-ingestion-receipt loop, and the dashboard itself via a headless
  browser. Given this is a test-data generator rather than the system
  whose correctness properties matter (that's Team 1a's pipeline, which
  already has 27 property tests specified against it), a from-scratch
  pytest suite for the sandbox itself was judged lower priority than
  getting the actual integration surface right — this is a reasonable
  next addition if the sandbox will be maintained long-term.
- **No OAuth/token simulation for the Slack-shaped API.** Real Slack uses
  OAuth bearer tokens; this sandbox reuses the same `X-API-Key` scheme as
  everything else. Simulating OAuth would add real complexity for zero
  testing value here — nothing about Requirement 1–2's extraction logic
  depends on *how* the source authenticates, only on the pipeline
  handling an unreachable/erroring source correctly, which the chaos
  injection covers regardless of auth scheme.
- **No production-grade secrets management.** API keys are plain
  environment variables. Fine for a sandbox; not something to carry into
  a production deployment unmodified.
