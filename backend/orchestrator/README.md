# Multi-Agent Orchestration System (Team 1b)

Part of the "Company Brain" Multi-Agent OS. Specialized agents pass discrete tasks to one
another through a LangGraph-based cognitive architecture; an Execution API starts and manages
business workflows and a Monitoring API streams their progress in real time. Backend /
functional scope: agents are deterministic stubs, except that each workflow's
information-gathering step searches Team 1A's knowledge base with the workflow's inputs. The
Search API tool calls Team 1A's service, or a local stand-in of its contract when
`SEARCH_API_MOCK=true`.

**Stack:** Python 3.11 · FastAPI · LangGraph · Redis · PostgreSQL · WebSockets

Specification: `1b-multi-agent-orchestration.docx` (requirements, design, 35 correctness
properties). Build runbook: `Execution_Sequence_MultiAgent_Orchestration.docx`. Progress:
`PHASE_STATUS.md`. Requirement and property coverage: `docs/traceability.md`.

## Setup

Requires Python 3.11, PostgreSQL 16 (port 5432) and Redis 7 (port 6379).

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows  (source .venv/bin/activate elsewhere)
python -m pip install -e ".[dev]"
copy .env.example .env              # then adjust; see Configuration
createdb -U postgres orchestrator   # role/database "orchestrator", as in .env.example
alembic upgrade head                # create the schema
python scripts/smoke.py             # both datastores reachable?
```

Redis on Windows: `.\tasks.ps1 redis` starts a local Memurai instance (see `PHASE_STATUS.md`);
elsewhere `make up` starts PostgreSQL and Redis with Docker Compose.

## Run

```bash
uvicorn orchestrator.app:app        # or: make run / .\tasks.ps1 run
python scripts/demo.py              # or: make demo / .\tasks.ps1 demo
```

`scripts/demo.py` starts the service, creates a procurement justification workflow, prints
every event streamed over the WebSocket and then the finished justification report.

`GET /health` reports whether PostgreSQL and Redis are reachable (200, or 503 naming the
unreachable store). It needs no credentials.

## Configuration (`.env`)

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL (asyncpg driver) |
| `REDIS_URL` | Redis |
| `API_KEYS` | Comma-separated keys accepted in `X-API-Key` |
| `JWT_SECRET` | Secret for bearer JWTs (HS256) |
| `SEARCH_API_MOCK` | `false` calls Team 1A; `true` serves a local stand-in of their contract |
| `SEARCH_API_URL`, `SEARCH_API_KEY` | Team 1A's endpoint and key |
| `SEARCH_API_PATH` | Search endpoint path (default `/search`) |
| `SEARCH_API_AUTH_HEADER` | Header carrying the key: `Authorization` (default) sends `Bearer <key>`; any other name, e.g. `X-API-Key`, sends the key as it is |
| `SEARCH_TOP_K` | Results per query (`top_k`); unset = Team 1A's default of 10 |
| `SEARCH_TIMEOUT_SECONDS` | Per-attempt timeout, default 25 s |
| `CORS_ALLOW_ORIGINS` | Comma-separated browser origins allowed to call the API (default none) |
| `API_DOCS_ENABLED` | Serve `/docs`, `/redoc`, `/openapi.json` (default `false`) |
| `LOG_LEVEL` | Logging level |

Fixed specification constants (120 s task limit, 10 loop iterations, 128,000 tokens, 30-day
retention, 3 search retries, two loop-backs, bottleneck thresholds) live in
`src/orchestrator/config.py`. The search timeout is 25 s rather than the design's 30 s so
that four attempts plus the 1 + 2 + 4 s backoff (107 s) finish inside the 120 s agent limit.

The service logs a warning at start-up when an API key is a published example value or
shorter than 16 characters, or `JWT_SECRET` is the example value or shorter than 32.

## Architecture

```
            REST (Execution API)                 WebSocket (Monitoring API)
                     |                                      ^
              api/execution.py                   monitoring/websocket_handler.py
                     |                                      | events (stored first)
                     v                                      |
   +------------------------- Orchestrator (core/) -------------------------+
   |  workflow graphs (workflows/)  ->  agent loop engine (agents/)          |
   |  transitions, timeouts, loop limit, persistence, resume/restart         |
   |  bottleneck detection (metrics/)                                        |
   +--------------------------------------------------------------------------+
            |                    |                         |
     Tool Registry        Context Store              PostgreSQL
     (tools/) + Search    (context/: Redis +         (models/db.py, Alembic):
     API client           PostgreSQL, 128K tokens)   state, definitions, logs,
                                                     metrics, events
```

`src/orchestrator/app.py` assembles everything in dependency order at start-up and closes it
on shutdown. A workflow's journey: `POST /workflows` stores its initial state and starts it in
the background → each step is routed to the agent for its role, with the workflow's context →
the agent runs inside a bounded, logged loop and may call tools (validated, e.g. the Search
API) → the transition is evaluated, persisted, then announced on the monitoring stream → on
completion the workflow's output document is produced and stored.

Workflows left running when the service stops are marked failed at the next start-up; the
customer can then resume them from the step where they stopped, or restart them.

## API

All Execution API requests need `X-API-Key: <key>` or `Authorization: Bearer <JWT>`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/workflows` | Create and start: `{"workflow_type", "input_parameters"}` |
| GET | `/workflows/{id}` | Current state |
| POST | `/workflows/{id}/cancel` | Cancel a running workflow |
| GET | `/workflows` | List; filters `status`, `workflow_type`, `created_after`, `created_before`; `limit`, `offset` |
| POST | `/workflows/{id}/resume` | Continue a failed workflow from where it stopped |
| POST | `/workflows/{id}/restart` | Start a failed workflow over as a new instance |
| WS | `/ws/workflows/{id}` | Current state first, then every event; send `{"last_event_id": "<uuid>"}` to replay missed events |

WebSocket clients authenticate with the same key or token, as headers or as `?api_key=` /
`?token=` query parameters. Event types: `agent_started`, `agent_completed`, `tool_invoked`,
`tool_result_received`, `state_transitioned`, `workflow_completed`, `workflow_failed`,
`bottleneck_detected`. Interactive API documentation is served at `/docs` when
`API_DOCS_ENABLED=true`.

Workflow types: `procurement_justification`, `vendor_onboarding`, `invoice_verification`,
`prompt_regression_test`.

`input_parameters` is any JSON object. One step of each workflow searches Team 1A's Search
API with a query built from it (the step also emits `tool_invoked` / `tool_result_received`):

| Workflow | Searching step | Query, from `input_parameters` |
|---|---|---|
| `procurement_justification` | `research` | `{item} vendor pricing and quotes` |
| `vendor_onboarding` | `compliance_check` | `vendor onboarding compliance requirements {vendor_name}` |
| `invoice_verification` | `cross_referencing` | `purchase order {po_number} {vendor} invoice` |
| `prompt_regression_test` | `test_generation` | `{prompt_name} prompt evaluation test cases` |

A `query` input replaces the template, and a `search_filters` object (e.g. `{"source_type":
"wiki", "date_from": "2026-01-01T00:00:00Z"}`) is passed to Team 1A as `filters`. Missing
fields are left out of the query. Every output document then carries two more fields:
`search` (`query`, `status` `ok` / `failed` / `not_run`, `total_count`, `error`) and
`supporting_evidence` (up to 5 results: `document_id`, `title`, `source_type`,
`relevance_score`, `chunk_index`, `excerpt`). A failed search never fails the workflow; the
document records why. The other fields of each document are still fixed stand-in values.

## Integration over Cloudflare Tunnel

Teams 1A, 1B and 1C each run their service locally and expose it with a Cloudflare quick
tunnel (`cloudflared`, installed with `winget install Cloudflare.cloudflared`). The full guide,
including what Teams 1A and 1C need and troubleshooting, is `Tunnel_Integration_Guide.docx`.

1. In `.env`, replace the example `API_KEYS` and `JWT_SECRET` with strong values. If a
   browser frontend calls the API directly, add its origin to `CORS_ALLOW_ORIGINS`.
2. Start PostgreSQL and Redis, then the service without auto-reload:
   `.\tasks.ps1 serve` (or `make serve`), which listens on `127.0.0.1:8000`.
3. In a second terminal: `.\tasks.ps1 tunnel` (or `make tunnel`). cloudflared prints the
   public URL, `https://<random>.trycloudflare.com`.
4. Check it from outside: `python scripts/tunnel_check.py https://<random>.trycloudflare.com`
   (add `--workflow` to run a workflow end to end, `--search` to probe Team 1A).
5. Share the URL and an API key with the other teams privately (not in a public channel).

Team 1C uses `https://<url>/workflows...` with `X-API-Key: <key>`, and the monitoring
stream at `wss://<url>/ws/workflows/{id}?api_key=<key>` (browsers cannot set WebSocket
headers, so the query parameter is the way to authenticate there).

To call Team 1A, set `SEARCH_API_MOCK=false`, `SEARCH_API_URL=https://<their-tunnel>/api/v1`,
`SEARCH_API_KEY=<their key>` and `SEARCH_API_AUTH_HEADER=X-API-Key` (path `/search`), then
restart the service. Their contract: `POST {SEARCH_API_URL}/search` with `{"query", "context",
"top_k"?, "filters"?}` (filters such as `source_type`, `date_from`), answered by
`{"results": [...], "total_count": n}` where each result has `chunk_text`, `relevance_score`,
`document_id`, `source_metadata`, `chunk_index`, `total_chunks` and `modality`. The local
stand-in (`SEARCH_API_MOCK=true`) answers in the same shape.

Quick tunnels are for testing: the URL changes every time cloudflared starts (share the
new one), there is no uptime guarantee, at most 200 requests can be in flight at once, and a
response must start within about 100 s. uvicorn already pings WebSocket clients every 20 s,
which keeps monitoring streams from being closed as idle.

## Testing

```bash
pytest                              # full suite (or: make test / .\tasks.ps1 test)
pytest --cov=orchestrator --cov-report=term-missing
```

Unit and property tests (Hypothesis) cover every subsystem; tests needing PostgreSQL or Redis
are skipped, not failed, when either is unreachable. `tests/test_integration.py` runs the
assembled service under uvicorn and drives it only over HTTP and a real WebSocket, each test on
an ephemeral PostgreSQL schema built by the project's own migration and a spare Redis database.
`docs/traceability.md` maps every acceptance criterion and correctness property to its tests;
`tests/test_traceability.py` keeps that matrix accurate.

## Status

All runbook phases complete (Phases 12 and 13 delivered together as Phase 12); see
`PHASE_STATUS.md`. Team 1A's Search API contract is confirmed and connected (see
"Integration over Cloudflare Tunnel").
