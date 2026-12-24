# Build Phase Status

Tracks execution against `Execution_Sequence_MultiAgent_Orchestration.docx`.
To resume: find the first phase not `Done`, satisfy its dependencies, work its steps.

| Phase | Title | Status | Notes |
|------:|-------|--------|-------|
| 1  | Foundations & Environment            | ✅ Done | Scaffold, pinned deps, async Alembic wiring, config. |
| 2  | Data Models & Database Schema        | ✅ Done | Domain models + 6 tables/7 indexes, applied and verified on PostgreSQL 16. |
| 3  | Tool Registry                        | ✅ Done | Registration, JSON Schema validation, structured errors. Properties 9–11. |
| 4  | Context Store                        | ✅ Done | Redis + PostgreSQL, 128K token ceiling, 30-day retention. Properties 12–13. |
| 5  | Agent Loop Engine                    | ✅ Done | Bounded loop, cycle detection, prompts, logging. Properties 14–18. |
| A  | Gate — Checkpoint 1                   | ✅ Passed | Full suite green: 120 tests across all six subsystems. |
| 6  | Orchestrator Core                    | ✅ Done | Routing, transitions, timeout, persistence. Properties 1–4, 6, 7. |
| 7  | Workflow Definitions                 | ✅ Done | Four business workflows + output documents. Properties 5, 8, 31. |
| 8  | Search API Integration               | ✅ Done | Retry ×3 with backoff, context enrichment, per-workflow cache. Properties 19–21. |
| B  | Gate — Checkpoint 2                   | ✅ Passed | Full suite green: 219 tests, 0 skipped. |
| 9  | Execution API                        | ✅ Done | Create/get/cancel/list + auth; agreed resume/restart. Properties 22–26. |
| 10 | Monitoring API (WebSocket)           | ✅ Done | Initial state, broadcast, stored events, replay. Properties 27–30. |
| 11 | Bottleneck Detection                 | ✅ Done | Per-invocation metrics, p95 flagging, +50% timeout. Properties 32–35. |
| 12 | Integration & Wiring                 | ✅ Done | Delivered together with 13 as "Phase 12". `app.py` composition root, `/health`. |
| 13 | Integration Tests, Docs & Final      | ✅ Done | Delivered with 12. Integration tests, demo, README, traceability, coverage. Final checkpoint green. |

## Environment

- Python 3.11.9, `.venv` at repo root, package installed editable.
- **PostgreSQL 16.15** installed natively (service `postgresql-x64-16`, port 5432);
  role and database `orchestrator` created to match `.env`. No containers in use.
- **Redis 7.2.5** available via Memurai Developer 4.1.2 on port 6379, run as a user
  process from `%LOCALAPPDATA%\Memurai` (installed per Windows user: the MSI from
  `winget download Memurai.MemuraiDeveloper`, extracted with `msiexec /a` - no admin rights
  needed). Start it with `.\tasks.ps1 redis`.
- `scripts/smoke.py` reports both datastores reachable.

## Phase 1 — completion record (2026-08-29)

Repo scaffold: `pyproject.toml` (16 pinned deps + dev), `src/orchestrator/` with all 9
subpackages, `config.py` centralizing the spec constants, `.env(.example)`, `alembic.ini` +
async `migrations/env.py`, `Makefile` + `tasks.ps1`, `scripts/smoke.py`, `README.md`,
`.gitignore`, `requirements.lock` (63 packages). Package and subpackages import; 5 tests passing.

## Phase 2 — completion record (2026-08-30)

**Domain models** (`src/orchestrator/models/`):
- `workflow.py` — `WorkflowType`, `WorkflowStatus`, `WorkflowState` (LangGraph TypedDict
  channel), `WorkflowDefinition` dataclass, the Execution API request/response models, and
  `workflow_state_to_response()` mapping the state channel onto the API layer.
- `agent.py` — `AgentRole` (13 roles), `AgentLoopStep` (6 steps, declaration order is the
  Property 16 contract), `AgentExecutionStatus`, `TaskPayload`, `AgentOutput`, `IterationLog`.
- `tool.py` — `ToolCategory`, `ToolDefinition`, `ToolError` (exactly 3 fields per Property 11).
- `events.py` — `MonitoringEventType` (8 types), `MonitoringEvent` with `to_dict()`.

**Persistence** (`models/db.py`): SQLAlchemy 2.0 `DeclarativeBase` + the 6 spec tables with
PostgreSQL `UUID`/`JSONB`/`ARRAY(Text)`/`TIMESTAMPTZ`, both unique constraints, 4 foreign keys,
and all 7 indexes including the partial `idx_context_expires`.

**Alembic**: `target_metadata = Base.metadata`, `compare_type=True`; revision `0001` creates all
tables/indexes with a full FK-safe `downgrade()`.

**Verified:**
- `pytest` → **52 passed** (was 5).
- `alembic upgrade head --sql` renders the complete DDL offline.
- Live on PostgreSQL 16: `alembic upgrade head` → `0001 (head)`; 6 tables + 7 indexes present;
  `idx_context_expires` carries `WHERE (expires_at IS NOT NULL)`.
- `alembic downgrade base` drops all 6 tables cleanly; re-upgrade recreates all 6.
- Alembic `compare_metadata` reports **no drift** between the applied schema and the ORM models.

**Open questions raised for the guide** (see the Week 2 report): serialization format for
`workflow_definitions.graph_definition`; FK delete semantics for the 30-day retention purge;
JSON Schema draft for `output_schema`.

## Phase 3 - completion record (2026-08-31)

**Tool Registry** (`src/orchestrator/tools/registry.py`): `register()`, `get()`,
`validate_input()`, `invoke()` and `list_tools_for_agent()` exactly as the design document
names them, plus `unregister()`/`list_tools()`.

- Input parameters are validated against the tool's JSON Schema with a cached
  `Draft202012Validator` (one per tool, rebuilt on re-registration).
- `invoke()` order is fixed: unknown tool -> `unavailable`; schema mismatch ->
  `validation_error` **before the handler is touched**; no implementation -> `unavailable`;
  handler raises -> `execution_error` carrying the tool's own `retryable` flag.
- An illegal `input_schema` is rejected at registration rather than on first call.
- Registering a tool makes it invocable immediately (Requirement 3.5).
- Handlers may be sync or async; `invoke()` awaits only when needed.

**Two elided bodies in the document, resolved without changing `ToolDefinition`:**
implementations are supplied as an optional handler at registration, and role availability as
optional roles at registration (a tool registered with no roles reaches every agent, which is
what Requirement 6.1 asks for the Search tool).

**Verified:** `pytest` -> **76 passed** (was 52). Properties 9, 10 and 11 are covered by
Hypothesis property tests; Property 10 additionally asserts via a spy handler that rejection
happens before execution. The document's own `search_api` definition round-trips end to end.

**Open questions raised for the guide** (see the Week 3 report): whether tool outputs should be
validated against the stored `output_schema`; whether a per-tool timeout is intended, given
`timeout` is listed as an error type but never specified; confirmation of the JSON Schema draft.

## Phase 4 - completion record (2026-09-01)

**Context Store** (`src/orchestrator/context/store.py`): `store_agent_output()`,
`get_context()`, `mark_workflow_complete()` and the token-limit helpers named in the design
document, plus `purge_expired()`.

- Writes go to Redis under the documented `ctx:{workflow_id}:{step_id}` key and are upserted
  into `workflow_context`; the table's UNIQUE(workflow_id, step_id) makes a repeat write an
  update rather than a duplicate row.
- Reads use a per-workflow Redis SET of step ids (`ctxkeys:{workflow_id}`, SADD on write), so a
  read fetches only that workflow's keys rather than walking the keyspace with KEYS or SCAN.
  (First built with SCAN; switched to the runbook's SET index in the post-review fixes below.)
- Token accounting uses tiktoken `cl100k_base`. Summarisation triggers at 90% of the 128,000
  ceiling and continues oldest-first until the whole context is back inside the bound, so the
  ceiling holds even when a single entry is oversized. Compression is deterministic
  (truncation with a marker), matching the deterministic-stub agent model.
- `mark_workflow_complete()` stamps a 30-day `expires_at` in PostgreSQL and clears Redis;
  `purge_expired()` performs the deletion the retention requirement calls for.

**Verified:** `pytest` -> **97 passed** (was 76). Properties 12 and 13 are covered, including a
Hypothesis round-trip over arbitrary step ids and outputs. Measured behaviour: eight 36,000-token
entries settle at ~109,000 tokens (never above 128,000), warm reads ~2 ms, Redis cleared on
completion with all rows retained in PostgreSQL.

**Open questions raised for the guide** (see the Week 4 report): what a summary should preserve;
whether reasoning traces belong in the context window; who runs the retention purge; and whether
the 50 ms budget is measured warm or cold.

## Phase 5 - completion record (2026-09-02)

**Agent Loop Engine** (`src/orchestrator/agents/loop_engine.py`): the bounded deterministic
cycle from Requirement 5, plus `ScriptedAgent` and stub helpers in `stub_agents.py`.

- The engine owns the loop and the step ordering; the agent supplies reasoning and the
  decision. That split is what makes the iteration cap, cycle check and step order enforceable
  and observable.
- `_execute_iteration` visits all six steps in order and returns the recorded trace, so
  Property 16 is asserted against real observed behaviour rather than inferred.
- `execute_tool` is always visited; on the "respond" branch it is a recorded no-op. When the
  action names a tool the agent is permitted to use, it is invoked through the Phase 3 registry,
  and a tool failure comes back as a structured result the agent evaluates next iteration.
- Cycle detection compares what the agent produced (result, action, reasoning) and ignores loop
  bookkeeping such as the iteration counter.
- `_build_system_prompt` names the agent's role and only its own tools, enriched with registry
  descriptions when available.
- Every iteration that executes is logged and persisted to `agent_loop_logs`, including the
  iteration that triggers cycle detection.

**Document issues corrected** (all flagged in the Week 5 report): `_execute_iteration` is called
but never defined; the sample returns on cycle detection before logging, contradicting
Requirement 5.5; the sample passes an `AgentOutput` into `result=`, which is typed as a dict.

**Verified:** `pytest` -> **120 passed** (was 97). Properties 14-18 all covered by Hypothesis
property tests. Observed: completed in 3 iterations, cycle detected at iteration 2, timeout at
exactly 10 with 10 agent calls, and the six-step trace in documented order.

A whitespace-only reasoning trace was found during testing to slip past the placeholder check
(a blank string is truthy in Python) and would have breached Property 18; the engine now treats
blank as absent.

## Gate A - Checkpoint 1 (2026-09-02)

The document's first checkpoint. Full suite green: environment 5, models 20, schema 27, tool
registry 24, context store 21, agent loop 23 - **120 tests passing**. Open questions are recorded
in the weekly reports rather than resolved silently.

## Phase 6 - completion record (2026-09-03)

**Orchestrator Core** (`src/orchestrator/core/`): `orchestrator.py`, plus `agent_registry.py`,
`graph.py`, `state_persister.py` and `events.py`.

- `WorkflowGraph` is a declarative description - entry point, node-to-role map, direct edges,
  conditional routers with their branch maps, and an optional error node. The orchestrator
  evaluates these itself to pick exactly one successor, which a compiled graph object could not
  support. Phase 7 builds the LangGraph StateGraph from the same structure, and `to_dict()` is
  the serialisable form for the `graph_definition` column.
- `instantiate_workflow()` validates every required role **before any write**, so a rejected
  instantiation leaves no row behind; the resolved version is recorded on the instance.
- `execute_node()` routes to the role-matched agent with every context entry present at routing
  time, and runs it under an injectable task limit defaulting to 120 seconds. On overrun the task
  is cancelled cleanly, marked failed, and the workflow follows its error node if one is declared
  or ends failed if not.
- `transition_state()` resolves exactly one successor or terminates, persists **before** emitting
  so a crash cannot announce an unstored transition, and holds the documented
  `lock:{workflow_id}` Redis lock for the whole transition when a client is supplied.
- `EventEmitter` is the minimal interface plus an in-memory collector; Phase 10 supplies the
  WebSocket emitter.

**Document gaps resolved** (all flagged in the Week 6 report): the constructor omits the agent
loop engine although agents can only run through it; "the configured error-handling path" is
never defined; the graph is stored compiled yet edges must be evaluated.

**Verified:** `pytest` -> **149 passed** (was 120). Properties 1, 2, 3, 4, 6 and 7 all covered.
Observed end to end on live infrastructure: instantiation persisted, context accumulating across
research/analysis/document_generation, the conditional branch taken correctly, state reloaded
from the database equal to the in-memory state, and the Redis lock genuinely blocking a second
transition until released.

**Open questions raised for the guide** (see the Week 6 report): whether a cycle-detected or
iteration-capped agent should fail the workflow or continue; what resumption after a restart
requires operationally; confirmation of the graph descriptor now that it is also the stored form.

## Phase 7 - completion record (2026-09-04)

**Workflow definitions** (`src/orchestrator/workflows/`): `procurement.py`,
`vendor_onboarding.py`, `invoice_verification.py`, `prompt_regression.py`, plus
`builder.py` and deterministic `agents.py`.

- Each workflow is described once as a `WorkflowGraph` and compiled from that same
  description into a LangGraph `StateGraph`, so the structure the Orchestrator routes on and
  the state machine the requirements call for cannot drift apart.
- Shapes match the document exactly: procurement loops back to research when analysis is not
  approved; vendor onboarding loops back to compliance when verification is not compliant;
  invoice verification and prompt regression are linear.
- Each workflow declares a JSON Schema for its output and a builder that assembles that
  document from the agents' outputs. The Orchestrator produces and stores the document when a
  workflow completes (Requirement 9.5).
- Deterministic agents produce schema-conformant results, so all four workflows run end to end
  and their documents are validated without a model runtime.

**Document contradiction resolved with the user:** Requirements 9.2 and 9.3 name document
verification, approval routing and cross-referencing agents, but the document's own `AgentRole`
enum omits all three. Acceptance criteria outrank the illustrative enum (the precedent set in
Phase 5), so the three roles were added; without them two workflows could not give each step its
own agent. `AgentRole` now has 16 members.

**Verified:** `pytest` -> **182 passed** (was 149). Properties 5, 8 and 31 all covered. Observed:
all four workflows run to completion producing schema-valid documents with real content, and both
conditional branches route back correctly when their condition is not met.

**Open questions raised for the guide** (see the Week 7 report): the three missing roles should be
corrected in the document; a workflow whose condition never becomes satisfiable loops
indefinitely, since no total step ceiling is specified (since closed by the runbook's step guard,
below); and the document does not say which agent output a branch condition should read.

## Post-review consistency fixes

A review of code, documents and decks against the runbook. No next-phase work.

- **Workflow step ceiling** (runbook Phase 7 note): `workflow_max_steps = 25` in `config.py`,
  injectable as `Orchestrator(max_workflow_steps=...)`. `transition_state()` ends a workflow
  `failed` (persist, then `workflow_failed` event) when the ceiling is reached and the workflow
  still has somewhere to go; a workflow reaching `END` is unaffected.
- **Context Store key index** (runbook Phase 4 note): per-workflow SET `ctxkeys:{workflow_id}`
  replaces the SCAN-based read; `mark_workflow_complete()` clears the index with the entries.
- Docstrings corrected (`AgentRole` is no longer the design's list verbatim; `stub_agents.py`
  is not what Phase 7 builds on). README/Makefile brought in line with `tasks.ps1`.
- Runbook status lines ticked for Phases 1-7 and Gate A, with the builder file name and the
  cycle-detection note matched to the code. Stale text fixed in the Week 3-7 decks and the
  baseline deck.
- Redis installed for the current Windows user (Memurai Developer 4.1.2 / Redis 7.2.5).

**Verified:** `pytest` -> **187 passed, 0 skipped** (was 182) against live PostgreSQL and Redis.

## Guidance received (2026-10-14)

Answers from the company on the open questions of Weeks 6 and 7:

- **Loop limit:** repeated research/analysis cycles are resource-intensive, so a conditional
  loop-back may be taken at most **twice**. Implemented for both looping workflows
  (procurement `analysis -> research`, vendor onboarding `document_verification ->
  compliance_check`): `workflow_max_loops = 2`, injectable as
  `Orchestrator(max_workflow_loops=...)`. Loop-backs are the graph's structural back-edges
  (`WorkflowGraph.loop_back_edges()`), counted per edge in `state["context"]["loop_counts"]`;
  forward edges never count. At the limit the workflow ends `failed` with a
  `workflow_failed` event naming the edge, its state intact. The 25-step ceiling remains a
  backstop.
- **Stalled agents:** the customer chooses whether to **resume or restart**. Recorded for the
  Execution API (Phase 9); a run stopped at the loop limit already keeps everything needed.

**Verified:** `pytest` -> **198 passed** (13 loop-limit tests replace the two that expected
endless looping).

## Phase 8 - completion record (2026-10-14)

**Search API integration** (`src/orchestrator/tools/search_client.py`, `search_mock.py`):
`SearchAPIClient.search()` over an httpx `AsyncClient`, registered as the design's
`search_api` tool with no role scope, so every agent may use it (Requirement 6.1).

- Forwards `POST {SEARCH_API_URL}/search` with `{"query", "context", "filters"?}` (6.2, 6.4);
  the context summary is a deterministic, bounded rendering of the routed context
  (`summarize_context()`, same approach as Phase 4 summarisation).
- Retries with tenacity: the first call plus **3 retries**, waits **1 s, 2 s, 4 s** (6.3);
  transport errors, error statuses and malformed bodies all count as failures. When every
  attempt fails the agent gets a structured `unavailable`, `retryable=false` error, as the
  runbook asks, never an exception.
- Results are cached in the Context Store under `search:{workflow_id}:{query_hash}` (6.5),
  tracked in `searchkeys:{workflow_id}` and cleared with the context on completion.
  Failures are never cached.
- Team 1a's contract is not yet available, so a mock of the documented shape serves the tool
  (`SEARCH_API_MOCK=true`). Going live is configuration only: `SEARCH_API_MOCK=false`,
  `SEARCH_API_URL`, and `SEARCH_API_KEY` (sent as a Bearer token).
- The Tool Registry now passes an invocation context (`workflow_id`, `step_id`, routed
  `context`) to handlers that declare `tool_context`, supplied by the agent loop. Validation
  is unchanged, and an agent cannot forge it through its tool input.

**Document issues resolved** (flagged in the Week 8 report): the sample's
`stop_after_attempt(3)` allows only two retries, contradicting Requirement 6.3, Property 19 and
the 1 s/2 s/4 s timeout table, so the requirements were followed. The sample's `hash(query)`
is salted per process and would orphan the cache on restart, so a SHA-256 of query and filters
is used. The document never says how a tool learns which workflow it serves, which the
invocation context resolves.

**Verified:** `pytest` -> **219 passed, 0 skipped** (was 198). Properties 19-21 are covered by
Hypothesis property tests against a counting mock transport with an injected sleep (exact
call counts and waits). Caching is verified on live Redis, and a procurement run completes
end to end with its analysis agent searching through the registry, its context included in
the request.

## Gate B - Checkpoint 2 (2026-10-14)

The document's second checkpoint. Orchestrator properties (P1-P4, P7), workflow properties
(P5, P8, P31) and search properties (P19-P21) all pass, and a workflow is instantiated and
driven to completion in-process. Full suite **219 passed, 0 skipped** across environment 5,
models 20, schema 27, tool registry 26, context store 22, agent loop 23, orchestrator 29,
workflows 48, search 19.

## Phase 9 - completion record (2026-10-15)

**Execution API** (`src/orchestrator/api/execution.py`, `auth.py`): a FastAPI `router` with the
design document's four endpoints, every one behind `verify_authentication`. The Orchestrator is
read from `app.state.orchestrator`, which the Phase 12 application assembly provides.

- `POST /workflows` validates and stores the initial state, then answers with the id and
  initial status while the workflow runs in the background (`Orchestrator.start_workflow` /
  `run_workflow`), as the runbook advises for the 2-second budget (Requirement 7.3). Unknown
  type or unregistered role -> 422 with no instance created.
- `GET /workflows/{id}` returns the latest persisted state (7.2); unknown id -> 404.
- `POST /workflows/{id}/cancel` (7.4) stops the background run first, then stores `cancelled`
  under the transition lock and starts the 30-day context retention (4.4). Only a running
  workflow can be cancelled (else 409). Cancellation is final: `transition_state()` defers
  to a terminal stored status, and `StatePersister.save()` never overwrites a cancelled row.
- `GET /workflows` (7.6) filters by status, type and creation-date range in one parameterised
  query over the indexed columns, newest first, with `limit`/`offset` paging.
- Authentication (7.5): an `X-API-Key` from `API_KEYS` or a bearer JWT (HS256, `JWT_SECRET`,
  expiry enforced when present); anything else -> 401 with `WWW-Authenticate: Bearer`.
- **Agreed addition beyond Requirement 7** (company guidance of 2026-10-14):
  `POST /workflows/{id}/resume` continues a failed workflow from the step where it stopped,
  with loop counts reset (the open question of the Week 8 report, pending confirmation);
  `POST /workflows/{id}/restart` starts it over as a new instance with the same inputs, leaving
  the failed one untouched. Both apply only to failed workflows (409 otherwise); cancelled
  stays final.
- `StatePersister.create()` now stores the state's own timestamps, so a workflow's state, its
  GET response and its list entry agree.

**Document issues** (flagged in the Week 9 report): no response is specified for cancelling
a workflow that is not running, for an unknown id, or for an unregistered role at creation
(409, 404 and 422 were used); "trigger" is never defined beyond instantiation, so the
background run was added; no token-issuing mechanism is specified for the JWT option.

**Verified:** `pytest` -> **241 passed, 0 skipped** (was 219). Properties 22-26 covered,
P22, P25 and P26 by Hypothesis, against the real router over an in-process ASGI transport and
live PostgreSQL and Redis. Observed: creation answers well inside 2 s, a cancelled workflow
does not move when its agent finishes late, and resume/restart behave as agreed.

## Phase 10 - completion record (2026-10-15)

**Monitoring API** (`src/orchestrator/monitoring/`): `MonitoringAPI` with
`websocket_handler()` and `emit_event()` as the design document names them, the `EventStore`
with `store_event()` / `get_events_after()`, and a `router` for
`ws://host/ws/workflows/{workflow_id}` reading `app.state.monitoring_api` (set in Phase 12).

- `MonitoringAPI` is the Orchestrator's event emitter, so the Orchestrator is the single
  producer. Each event is **stored first, then** queued to every client watching that
  workflow (Requirements 8.2, 8.6). Delivery measured well under 500 ms on a real socket.
- On connection the client is registered **before** the state is read, then receives the
  current state as its first message (8.4); events raised meanwhile wait their turn.
- A client sending `{"last_event_id": ...}` receives every later event, oldest first, while
  live delivery waits (8.5). Events already delivered on that connection are not repeated.
  An unrecognised cursor replays the workflow's full history.
- The schema fixes `event_id` as a random UUID, which carries no order, so the store gives
  every event a strictly increasing `created_at` and stamps it on the event clients receive.
  Replay is a range scan on `idx_events_workflow_id`.
- `tool_invoked` and `tool_result_received` (8.3) are now emitted by the agent loop around
  every registry call; the Orchestrator hands its emitter to the engine it creates.
- **Agreed addition beyond Requirement 8:** connections need the Execution API's credentials
  (`X-API-Key` or bearer JWT, as headers or `?api_key=` / `?token=` for browsers);
  otherwise the handshake is refused. `check_credentials()` is shared by both APIs, and
  `verify_authentication` behaves exactly as before. An unknown workflow is closed with 4404.

**Document issues** (flagged in the Week 10 report): `event_id` is required to order replay but
is a random UUID; nothing in the design emits the tool events Requirement 8.3 lists; the state
message and event messages share one channel with no type field on the state; no behaviour is
given for an unknown cursor or an unknown workflow.

**Verified:** `pytest` -> **260 passed, 0 skipped** (was 241). Properties 27-30 covered,
P27, P29 and P30 by Hypothesis through the real handler, plus end-to-end tests over a real
WebSocket served by uvicorn on a local port: state first, two clients both receiving each event
within 500 ms, reconnection replay, refused handshake (403) and 4404 for an unknown workflow.

## Phase 11 - completion record (2026-10-15)

**Bottleneck detection** (`src/orchestrator/metrics/`): `MetricsStore` (persist + percentile)
and `BottleneckDetector` with `record_execution()`, `_handle_bottleneck()` and
`_apply_adaptive_response()` as the design document names them.

- The Orchestrator times every agent invocation, timed-out ones included, and records duration,
  token usage and tool calls in `execution_metrics` (Requirements 10.1, 10.4). Because the
  history is in PostgreSQL, the threshold survives a restart.
- An invocation slower than the 95th percentile (numpy) of **earlier** runs of the same role and
  task type is a bottleneck (10.2). Below `bottleneck_min_samples = 20` runs there is no
  threshold - the runbook's minimum-sample guard.
- Each bottleneck emits `bottleneck_detected` with exactly `agent_role`, `task_type`,
  `observed_duration` and `threshold`, in ms (10.3, Property 34).
- At 3 consecutive bottlenecks for a role, that role's task time limit is multiplied by exactly
  1.5, and the count restarts; a run inside the threshold ends a streak (10.5). The Orchestrator
  applies the raised limit to that role only.
- Each state transition's duration is carried on its `state_transitioned` /
  `workflow_completed` event (10.1, "each state transition").
- `AgentOutput` now carries `token_usage` and `tool_call_count`, filled by the agent loop: tool
  calls actually made, and tokens (cl100k_base, as the Context Store) of what the agent produced.

**Document issues** (flagged in the Week 11 report): Property 34 names the fields
`observed_duration`/`threshold` while the design sample writes `_ms` - the property was followed;
Requirement 10.5 says "more than 3" while the design and Property 35 act at 3 - design and property
followed; rerouting needs an alternate agent instance, and each role has one, so the time limit is
raised instead (agreed); with deterministic agents there is no model token usage, so the count
measures the agents' own output; the minimum sample size is not specified.

**Verified:** `pytest` -> **270 passed, 0 skipped** (was 260). Properties 32-35 covered,
P32-P34 by Hypothesis against live PostgreSQL. Observed: flagging matches numpy's p95 of the
history exactly; 3 consecutive bottlenecks give 120 s -> 180 s, 6 give 270 s; an agent that overran
the base limit completes once its role's limit is raised.

## Phase 12 - completion record (2026-10-19)

The runbook's Phases 12 (Integration & Wiring) and 13 (Integration Tests, Docs & Final
Checkpoint), delivered together as "Phase 12" to fast-track the project.

**Composition root** (`src/orchestrator/app.py`): `create_app()` builds every component inside
the FastAPI lifespan, in dependency order - PostgreSQL pool and Redis client, Tool Registry,
Context Store, Search API tool (the mock until Team 1A is live), state persister, event store and
Monitoring API, metrics store and bottleneck detector, agent registry, agent loop engine (with
iteration logging and tool events), Orchestrator. The four workflow definitions are registered and
recorded in `workflow_definitions` (idempotent; Req 2.5). The Execution router and the Monitoring
WebSocket are mounted. On shutdown, running work is cancelled and the datastores are closed. Served
by `uvicorn orchestrator.app:app`.

- `GET /health`: `SELECT 1` and `PING`; 200, or 503 naming the unreachable store. Open, like a
  load-balancer probe (flagged in the Week 12 report).
- **Agreed:** workflows left `running` by a previous process are marked `failed` ("interrupted by
  a service restart") at start-up, so the customer can resume or restart them (Req 2.2).

**Integration tests** (`tests/test_integration.py`): the real app under uvicorn, driven only over
HTTP and a real WebSocket. Each test gets an ephemeral PostgreSQL schema built by the project's own
migration (rendered by `alembic upgrade head --sql`) plus a spare Redis database, both removed
afterwards. The database role cannot create databases and Docker is not in use, so this stands in
for the runbook's throwaway containers. Scenarios:
- full procurement run (create, execute, monitor, complete);
- all four workflow types end to end;
- cancellation mid-execution;
- live WebSocket streaming with reconnection replay;
- bottleneck under repeated invocations (time limit raised);
- restart with an interrupted workflow resumed;
- loop limit and restart via the API;
- the Search tool wired for every agent;
- a crashing agent;
- refusal to start without the schema;
- authentication;
- health, including each datastore failing.

**Also:** `scripts/demo.py` (`make demo`) runs the whole flow and prints the streamed events and
the report; `docs/traceability.md` maps all 52 acceptance criteria and 35 properties to tests, kept
honest by `tests/test_traceability.py`; README rewritten as the project README; `pytest-cov`
added (dev only).

**Unbiased testing:** 18 deliberate defects were injected one at a time (auth bypass, broadcast
before storing, state not first, loop limit off, cancellation overwritable in the coordinator and
in storage, p95 comparison inverted, wrong timeout factor, too few retries, cache ignored, inputs
not validated, cycle detection off, token ceiling off, context not passed, steps run on the newest
definition, health always ok, interrupted runs not marked, traceability naming a missing test).
The first pass missed one: running steps on the newest definition was not caught by the Property 8
test, which was strengthened to run the remaining steps on the original version. All 18 are now
caught, and each file was restored byte-identical. Coverage review also found the "crashing run must
not stay running" and "timed-out step routed to its error node" paths untested; both now are.

## Final checkpoint (2026-10-19)

Full suite **290 passed, 0 skipped**, three consecutive runs, line coverage **97%**: environment 5,
models 20, schema 27, tool registry 26, context store 22, agent loop 23, orchestrator 30, workflows
48, search 19, execution API 22, monitoring 19, bottleneck 10, integration 16, traceability 3. All 35
correctness properties and all acceptance criteria are traced to tests. The demo and a real
`uvicorn` launch both work end to end.

## Cloudflare Tunnel readiness

Teams 1A, 1B and 1C integrate by exposing their locally run services through Cloudflare quick
tunnels. Changes, all configuration-driven (`config.py`, `app.py`, `tools/search_client.py`,
`tools/search_mock.py`):

- `CORS_ALLOW_ORIGINS` (default empty: no CORS headers, as before) for browser clients.
- `SEARCH_API_PATH` (default `/search`) and `SEARCH_API_AUTH_HEADER` (default `Authorization`,
  sent as `Bearer <key>`; any other header carries the raw key) to match Team 1A's contract; the
  mock answers at the configured path.
- `SEARCH_TIMEOUT_SECONDS` default 30 -> **25**: four attempts plus the 1 + 2 + 4 s backoff (107 s)
  now fit the 120 s agent limit (30 s gave 127 s).
- `API_DOCS_ENABLED` (default **false**): `/docs`, `/redoc`, `/openapi.json` are unauthenticated,
  so they are hidden unless enabled. The only change to existing behaviour.
- Start-up warning (never blocking) for example or short API keys / JWT secret.
- `scripts/tunnel_check.py`: pre-flight through the public URL (`--workflow`, `--search`).
- `serve` / `tunnel` targets in `tasks.ps1` and `Makefile`; README section and
  `Tunnel_Integration_Guide.docx`.

Already in place: uvicorn pings WebSocket clients every 20 s and trusts forwarding headers from
127.0.0.1, where cloudflared connects.

Environment: cloudflared 2026.10.5 installed (`winget install Cloudflare.cloudflared`); strong
API key and JWT secret generated into the local `.env`.

**Verified:** `pytest` -> **317 passed, 0 skipped** (27 new), two consecutive runs, coverage 98%;
12 of 12 injected faults caught. Live: `tasks.ps1 serve` + `tasks.ps1 tunnel` with
`tunnel_check.py --workflow` passed all 10 checks over a real quick tunnel (docs 404, no CORS
header by default); service down -> 502, tunnel down -> 530 / error 1033. Demo unchanged.

## Team 1A Search API connected

Team 1A's contract, confirmed with a live sample: `POST {SEARCH_API_URL}/search` (their URL ends
in `/api/v1`), key in `X-API-Key`, body `{"query", "context", "top_k"?, "filters"?}`, response
`{"results": [...], "total_count": n}` with `chunk_text`, `relevance_score`, `document_id`,
`source_metadata`, `chunk_index`, `total_chunks`, `modality` per result.

- Local `.env`: `SEARCH_API_MOCK=false`, their URL, key and `X-API-Key` header (not committed).
- Optional `SEARCH_TOP_K` (sent as `top_k`; unset = their default of 10).
- The stand-in now answers in their shape (honouring `top_k`) and under a URL prefix such as
  `/api/v1`, which it previously answered with 404.
- Tests always use the stand-in, whatever `.env` configures (autouse fixture in `conftest.py`).
- `tunnel_check.py --search` also fails if a result lacks an agreed field.

**Verified:** `pytest` -> **320 passed, 0 skipped**; 7 of 7 injected faults caught. Live: through
the tool registry, a filtered query returned 10 results from Team 1A; `tunnel_check.py
--workflow --search` passed all 14 checks over both teams' quick tunnels.

## Workflows connected to Team 1A's search (1A -> 1B -> 1C)

Team 1C saw identical outputs for different inputs: the stand-in agents never used the Search
tool. Now one step of each workflow searches Team 1A with a query built from the workflow's
inputs, and the results reach the output document Team 1C receives.

- `TaskPayload.input_parameters` (new, optional): the workflow's inputs, loaded by
  `Orchestrator.execute_node` from the stored instance, so agents can act on them.
- `SearchingStubAgent` (`workflows/agents.py`): selects `search_api` and terminates in the same
  iteration, so the existing agent loop runs the search (events, metrics, retries, per-workflow
  cache) and returns the results with the step's output. Used for `research`,
  `compliance_check`, `cross_referencing` and `test_generation`; query templates per workflow,
  `query` / `search_filters` inputs honoured. The stand-ins' other fields are unchanged.
- `search_evidence()` (`workflows/builder.py`): each document gains optional `search` and
  `supporting_evidence` (top 5, 500-character excerpts); both declared in every output schema,
  required fields unchanged. Workflow versions stay 1.0.0 (graphs unchanged, so failed runs of
  that version can still be resumed).
- A search that fails (Team 1A offline) is recorded as `search.status = "failed"`; the workflow
  completes.
- Tests: `tests/test_search_in_workflows.py` (24); three tests that counted searches or events
  of a procurement run now include the research step's search. The integration `history()`
  helper orders replayed events by timestamp: a final event can arrive live just before the
  replay when the connection lands between the last save and its broadcast (a test-only race).

**Verified:** `pytest` -> **344 passed, 0 skipped**; 12 of 12 injected faults caught. Demo with
the real configuration while Team 1A was offline: completed, `search.status = "failed"`
(DNS error after 4 attempts, about 7 s); with the stand-in: `ok`, 2 evidence items.
