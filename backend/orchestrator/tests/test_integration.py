"""Integration tests: the assembled service, end to end (Phase 12).

Every test runs the real application - ``create_app()`` with its lifespan - under uvicorn
on a local port, and talks to it only through its public interfaces: HTTP for the
Execution API and a real WebSocket for monitoring. Nothing inside the service is called
directly except to read back what it stored.

Each test is isolated on ephemeral datastores: a uniquely named PostgreSQL schema built by
the project's own Alembic migration and dropped afterwards, and a spare Redis database
flushed before and after. Skipped when PostgreSQL or Redis is unreachable.
"""
import asyncio
import io
import json
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import httpx
import pytest
import pytest_asyncio
import redis.asyncio as aioredis
import uvicorn
from alembic import command
from alembic.config import Config
from jsonschema import Draft202012Validator
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from orchestrator.agents import ScriptedAgent
from orchestrator.app import create_app
from orchestrator.config import settings
from orchestrator.models.agent import AgentOutput, AgentRole
from orchestrator.workflows import output_schema_for
from orchestrator.workflows.agents import default_agents

ROOT = Path(__file__).resolve().parents[1]
API_KEY = "integration-test-key"
JWT_SECRET = "integration-test-jwt-secret-0123456789"
SPARE_REDIS_DB = 15
PROCUREMENT = "procurement_justification"


# --------------------------------------------------------------------------- #
# Ephemeral datastores and a live server
# --------------------------------------------------------------------------- #
_migration_sql: str | None = None


def migration_sql() -> str:
    """The project's Alembic migration, rendered to SQL (offline mode)."""
    global _migration_sql
    if _migration_sql is None:
        buffer = io.StringIO()
        config = Config(str(ROOT / "alembic.ini"), output_buffer=buffer)
        config.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(config, "head", sql=True)
        _migration_sql = buffer.getvalue()
    return _migration_sql


def with_db(redis_url: str, db: int) -> str:
    parts = urlsplit(redis_url)
    return urlunsplit(parts._replace(path=f"/{db}"))


async def reachable(dsn: str, redis_url: str) -> bool:
    try:
        conn = await asyncpg.connect(dsn)
        await conn.close()
        client = aioredis.from_url(redis_url)
        await client.ping()
        await client.aclose()
        return True
    except Exception:  # noqa: BLE001 - availability probe
        return False


class Env:
    """One test's isolated datastores."""

    def __init__(self, dsn: str, schema: str, redis_url: str) -> None:
        self.dsn = dsn
        self.schema = schema
        self.redis_url = redis_url

    async def db(self) -> asyncpg.Connection:
        return await asyncpg.connect(self.dsn, server_settings={"search_path": self.schema})

    async def fetch(self, sql: str, *args):
        conn = await self.db()
        try:
            return await conn.fetch(sql, *args)
        finally:
            await conn.close()

    async def redis_keys(self, pattern: str) -> list:
        client = aioredis.from_url(self.redis_url)
        try:
            return [k async for k in client.scan_iter(match=pattern)]
        finally:
            await client.aclose()


@pytest_asyncio.fixture
async def env(monkeypatch):
    dsn = settings.asyncpg_dsn
    redis_url = with_db(settings.redis_url, SPARE_REDIS_DB)
    if not await reachable(dsn, redis_url):
        pytest.skip("PostgreSQL or Redis is not reachable")

    schema = f"it_{uuid.uuid4().hex[:12]}"
    admin = await asyncpg.connect(dsn)
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    environment = Env(dsn, schema, redis_url)
    conn = await environment.db()
    await conn.execute(migration_sql())
    await conn.close()
    flush = aioredis.from_url(redis_url)
    await flush.flushdb()

    monkeypatch.setattr(settings, "database_url", f"{settings.database_url}?search_path={schema}")
    monkeypatch.setattr(settings, "redis_url", redis_url)
    monkeypatch.setattr(settings, "api_keys", [API_KEY])
    monkeypatch.setattr(settings, "jwt_secret", JWT_SECRET)
    try:
        yield environment
    finally:
        await flush.flushdb()
        await flush.aclose()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """The real application served by uvicorn on a local port."""

    def __init__(self, agents: dict | None) -> None:
        self.app = create_app(agents=agents)
        self.port = free_port()
        self.http = f"http://127.0.0.1:{self.port}"
        self.ws = f"ws://127.0.0.1:{self.port}/ws/workflows"
        self._server = uvicorn.Server(uvicorn.Config(
            self.app, host="127.0.0.1", port=self.port, lifespan="on", log_level="warning",
        ))
        self._task: asyncio.Task | None = None

    async def start(self) -> "Server":
        self._task = asyncio.create_task(self._server.serve())
        deadline = time.perf_counter() + 15
        while not self._server.started:
            if self._task.done() or time.perf_counter() > deadline:
                raise RuntimeError("the application did not start")
            await asyncio.sleep(0.02)
        return self

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._server.should_exit = True
            await self._task

    def client(self, **headers) -> httpx.AsyncClient:
        headers = headers or {"X-API-Key": API_KEY}
        return httpx.AsyncClient(base_url=self.http, headers=headers, timeout=10)


@pytest_asyncio.fixture
async def serve(env):
    """Start the real app (optionally with substitute agents); stopped afterwards."""
    servers: list[Server] = []

    async def start(agents: dict | None = None) -> Server:
        server = await Server(agents).start()
        servers.append(server)
        return server

    yield start
    for server in servers:
        await server.stop()


# --------------------------------------------------------------------------- #
# Substitute agents and helpers
# --------------------------------------------------------------------------- #
class BlockingAgent:
    """Holds its step until released - keeps a workflow running on demand."""

    max_iterations = 10
    available_tools: list[str] = []

    def __init__(self, role: AgentRole, result: dict | None = None) -> None:
        self.role = role
        self.result = result or {}
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def execute(self, task_payload):
        self.started.set()
        await self.release.wait()
        return AgentOutput(result=dict(self.result), reasoning="released",
                           action="respond", should_terminate=True)


class TunableAgent:
    """Answers like the default research agent, after a configurable delay."""

    max_iterations = 10
    available_tools: list[str] = []

    def __init__(self, role: AgentRole, result: dict) -> None:
        self.role = role
        self.result = result
        self.delay = 0.0

    async def execute(self, task_payload):
        await asyncio.sleep(self.delay)
        return AgentOutput(result=dict(self.result), reasoning="researched",
                           action="respond", should_terminate=True)


RESEARCH_RESULT = {"vendor_comparison": [{"vendor": "Vendor A", "quoted_cost": 48000}]}


async def create(client: httpx.AsyncClient, workflow_type: str = PROCUREMENT,
                 params: dict | None = None) -> str:
    response = await client.post(
        "/workflows", json={"workflow_type": workflow_type, "input_parameters": params or {}}
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"
    return response.json()["workflow_id"]


async def wait_until_done(client: httpx.AsyncClient, workflow_id: str, timeout: float = 15) -> dict:
    deadline = time.perf_counter() + timeout
    while True:
        state = (await client.get(f"/workflows/{workflow_id}")).json()
        if state["status"] != "running":
            return state
        if time.perf_counter() > deadline:
            raise AssertionError(f"workflow still running: {state}")
        await asyncio.sleep(0.05)


async def history(server: Server, workflow_id: str) -> tuple[dict, list[dict]]:
    """Connect over the WebSocket and replay the workflow's full event history."""
    async with connect(f"{server.ws}/{workflow_id}",
                       additional_headers={"X-API-Key": API_KEY}) as ws:
        state = json.loads(await ws.recv())
        await ws.send(json.dumps({"last_event_id": str(uuid.uuid4())}))  # unknown -> all
        events = []
        while True:
            try:
                events.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=0.5)))
            except asyncio.TimeoutError:
                # A last event can arrive live ahead of the replay when the connection
                # lands between the final save and its broadcast; order by timestamp.
                return state, sorted(events, key=lambda e: datetime.fromisoformat(e["timestamp"]))


# --------------------------------------------------------------------------- #
# Full procurement run: create -> execute -> monitor -> complete
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_full_procurement_run_through_the_assembled_service(env, serve) -> None:
    server = await serve()
    async with server.client() as client:
        wid = await create(client, params={"amount_usd": 48000})
        final = await wait_until_done(client, wid)

    assert final["status"] == "completed"
    assert final["step_count"] == 3
    assert set(final["agent_outputs"]) == {"research", "analysis", "document_generation"}

    # Monitoring: the stream starts with the state, then the whole history in order.
    state, events = await history(server, wid)
    assert state["status"] == "completed"
    assert [e["event_type"] for e in events] == [
        "agent_started", "tool_invoked", "tool_result_received", "agent_completed",
        "state_transitioned",
        "agent_started", "agent_completed", "state_transitioned",
        "agent_started", "agent_completed", "workflow_completed",
    ]
    stored = await env.fetch(
        "SELECT event_id::text FROM monitoring_events WHERE workflow_id = $1::uuid "
        "ORDER BY created_at", wid)
    assert [r["event_id"] for r in stored] == [e["event_id"] for e in events]

    # The justification report is produced, stored and valid.
    (row,) = await env.fetch(
        "SELECT output_document, input_parameters FROM workflow_instances "
        "WHERE workflow_id = $1::uuid", wid)
    document = json.loads(row["output_document"])
    Draft202012Validator(output_schema_for(PROCUREMENT)).validate(document)
    assert document["recommendation"]
    assert events[-1]["payload"]["output_document"] == document
    assert json.loads(row["input_parameters"]) == {"amount_usd": 48000}

    # Every agent run was logged (Req 5.5) and measured (Req 10.4).
    logs = await env.fetch(
        "SELECT agent_role FROM agent_loop_logs WHERE workflow_id = $1::uuid", wid)
    metrics = await env.fetch(
        "SELECT agent_role, token_usage FROM execution_metrics WHERE workflow_id = $1::uuid", wid)
    roles = {"research", "analysis", "document_generation"}
    assert {r["agent_role"] for r in logs} == roles
    assert {r["agent_role"] for r in metrics} == roles
    assert all(r["token_usage"] > 0 for r in metrics)

    # Context retained 30 days in PostgreSQL, cleared from Redis (Req 4.4).
    context = await env.fetch(
        "SELECT EXTRACT(EPOCH FROM (expires_at - NOW())) / 86400 AS days "
        "FROM workflow_context WHERE workflow_id = $1::uuid", wid)
    assert len(context) == 3
    assert all(29.9 < float(r["days"]) <= 30 for r in context)
    assert await env.redis_keys(f"ctx*{wid}*") == []

    # The four workflow definitions were recorded with their versions (Req 2.5).
    definitions = await env.fetch(
        "SELECT workflow_type, version FROM workflow_definitions ORDER BY workflow_type")
    assert [(r["workflow_type"], r["version"]) for r in definitions] == [
        ("invoice_verification", "1.0.0"), ("procurement_justification", "1.0.0"),
        ("prompt_regression_test", "1.0.0"), ("vendor_onboarding", "1.0.0"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("workflow_type", [
    "procurement_justification", "vendor_onboarding",
    "invoice_verification", "prompt_regression_test",
])
async def test_every_business_workflow_completes_with_a_valid_document(
    env, serve, workflow_type: str
) -> None:
    server = await serve()
    async with server.client() as client:
        wid = await create(client, workflow_type)
        final = await wait_until_done(client, wid)

    assert final["status"] == "completed"
    (row,) = await env.fetch(
        "SELECT output_document FROM workflow_instances WHERE workflow_id = $1::uuid", wid)
    document = json.loads(row["output_document"])
    Draft202012Validator(output_schema_for(workflow_type)).validate(document)
    assert document["workflow_type"] == workflow_type


# --------------------------------------------------------------------------- #
# WebSocket streaming during execution
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_events_stream_live_while_the_workflow_runs(env, serve) -> None:
    agents = default_agents()
    research = BlockingAgent(AgentRole.RESEARCH, RESEARCH_RESULT)
    agents[AgentRole.RESEARCH] = research
    server = await serve(agents)

    async with server.client() as client:
        wid = await create(client)
        await asyncio.wait_for(research.started.wait(), timeout=5)

        async with connect(f"{server.ws}/{wid}?api_key={API_KEY}") as ws:
            state = json.loads(await ws.recv())
            assert state["status"] == "running"
            assert state["current_node"] == "research"

            research.release.set()
            live = []
            while not live or live[-1]["event_type"] != "workflow_completed":
                live.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=5)))

        assert [e["event_type"] for e in live] == [
            "agent_completed", "state_transitioned",
            "agent_started", "agent_completed", "state_transitioned",
            "agent_started", "agent_completed", "workflow_completed",
        ]

        # A second client resuming after the first live event receives the rest, in order.
        async with connect(f"{server.ws}/{wid}", additional_headers={"X-API-Key": API_KEY}) as late:
            await late.recv()
            await late.send(json.dumps({"last_event_id": live[0]["event_id"]}))
            replayed = [json.loads(await asyncio.wait_for(late.recv(), timeout=5))
                        for _ in live[1:]]
        assert [e["event_id"] for e in replayed] == [e["event_id"] for e in live[1:]]


# --------------------------------------------------------------------------- #
# Cancellation mid-execution
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_cancelling_a_running_workflow_stops_it_for_good(env, serve) -> None:
    agents = default_agents()
    research = BlockingAgent(AgentRole.RESEARCH, RESEARCH_RESULT)
    agents[AgentRole.RESEARCH] = research
    server = await serve(agents)

    async with server.client() as client:
        wid = await create(client)
        await asyncio.wait_for(research.started.wait(), timeout=5)

        response = await client.post(f"/workflows/{wid}/cancel")
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
        events_at_cancel = len(await env.fetch(
            "SELECT 1 FROM monitoring_events WHERE workflow_id = $1::uuid", wid))

        research.release.set()  # the agent finishing late must change nothing
        await asyncio.sleep(0.3)
        state = (await client.get(f"/workflows/{wid}")).json()
        assert state["status"] == "cancelled"
        assert state["step_count"] == 0
        assert len(await env.fetch(
            "SELECT 1 FROM monitoring_events WHERE workflow_id = $1::uuid", wid)) == events_at_cancel

        assert (await client.post(f"/workflows/{wid}/cancel")).status_code == 409
        assert (await client.post(f"/workflows/{wid}/resume")).status_code == 409


# --------------------------------------------------------------------------- #
# Bottleneck detection under repeated invocations
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_repeatedly_slow_agent_is_flagged_and_given_more_time(env, serve) -> None:
    agents = default_agents()
    research = TunableAgent(AgentRole.RESEARCH, RESEARCH_RESULT)
    agents[AgentRole.RESEARCH] = research
    server = await serve(agents)

    async with server.client() as client:
        first = await create(client)
        assert (await wait_until_done(client, first))["status"] == "completed"

        # Seeded history: 20 more fast research runs of this task type.
        conn = await env.db()
        await conn.executemany(
            "INSERT INTO execution_metrics (workflow_id, agent_role, task_type, duration_ms, "
            "token_usage, tool_call_count) VALUES ($1::uuid, 'research', $2, 1.0, 10, 0)",
            [(first, PROCUREMENT)] * 20,
        )
        await conn.close()

        slow = []
        for delay in (0.2, 0.4, 0.8):  # each slower than everything before it
            research.delay = delay
            wid = await create(client)
            assert (await wait_until_done(client, wid))["status"] == "completed"
            slow.append(wid)

    flagged = await env.fetch(
        "SELECT workflow_id::text AS wid, payload FROM monitoring_events "
        "WHERE event_type = 'bottleneck_detected' ORDER BY created_at")
    assert [r["wid"] for r in flagged] == slow
    for row in flagged:
        payload = json.loads(row["payload"])
        assert set(payload) == {"agent_role", "task_type", "observed_duration", "threshold"}
        assert payload["agent_role"] == "research"
        assert payload["observed_duration"] > payload["threshold"]

    # Announced on the monitoring stream...
    _state, events = await history(server, slow[-1])
    assert "bottleneck_detected" in [e["event_type"] for e in events]
    # ...and three in a row raised research's time limit by exactly 50%.
    detector = server.app.state.bottleneck_detector
    assert detector.timeout_for("research", 120) == pytest.approx(180)
    assert detector.timeout_for("analysis", 120) == 120


# --------------------------------------------------------------------------- #
# Restart: interrupted workflows can be resumed (Req 2.2)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_workflow_interrupted_by_a_restart_can_be_resumed(env, serve) -> None:
    agents = default_agents()
    research = BlockingAgent(AgentRole.RESEARCH, RESEARCH_RESULT)
    agents[AgentRole.RESEARCH] = research
    first = await serve(agents)
    async with first.client() as client:
        wid = await create(client)
        await asyncio.wait_for(research.started.wait(), timeout=5)
    await first.stop()  # the service goes down mid-run

    second = await serve()  # a fresh process, same datastores
    async with second.client() as client:
        state = (await client.get(f"/workflows/{wid}")).json()
        assert state["status"] == "failed"
        _s, events = await history(second, wid)
        assert events[-1]["event_type"] == "workflow_failed"
        assert "restart" in events[-1]["payload"]["reason"]

        assert (await client.post(f"/workflows/{wid}/resume")).status_code == 200
        final = await wait_until_done(client, wid)
    assert final["status"] == "completed"
    assert final["step_count"] == 3

    # Definitions are recorded once, however many times the service starts.
    assert len(await env.fetch("SELECT 1 FROM workflow_definitions")) == 4


# --------------------------------------------------------------------------- #
# Loop limit and restart through the API; Search tool wired in
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_loop_limit_then_restart_through_the_api(env, serve) -> None:
    server = await serve(default_agents(approved=False))
    async with server.client() as client:
        wid = await create(client, params={"amount_usd": 1})
        stopped = await wait_until_done(client, wid)
        assert stopped["status"] == "failed"
        assert stopped["step_count"] == 6  # research x3, analysis x3: two loop-backs

        response = await client.post(f"/workflows/{wid}/restart")
        assert response.status_code == 200
        new = response.json()["workflow_id"]
        assert new != wid
        assert (await wait_until_done(client, new))["status"] == "failed"
        assert (await client.get(f"/workflows/{wid}")).json()["step_count"] == 6


@pytest.mark.asyncio
async def test_agents_reach_the_search_tool_in_the_assembled_service(env, serve) -> None:
    agents = default_agents()
    agents[AgentRole.ANALYSIS] = ScriptedAgent(
        AgentRole.ANALYSIS,
        [
            AgentOutput(result={"tool_input": {"query": "GPU cluster pricing"}},
                        reasoning="check the market", action="search_api"),
            AgentOutput(result={"approved": True, "cost_analysis": {"lowest_cost": 48000}},
                        reasoning="approved", action="respond", should_terminate=True),
        ],
        available_tools=["search_api"],
    )
    server = await serve(agents)
    for role in AgentRole:
        assert "search_api" in {
            t.name for t in server.app.state.tool_registry.list_tools_for_agent(role)
        }

    async with server.client() as client:
        wid = await create(client)
        assert (await wait_until_done(client, wid))["status"] == "completed"

    _state, events = await history(server, wid)
    tool_events = [e for e in events if e["event_type"].startswith("tool_")]
    # The research step's own search, then the analysis agent's.
    assert [(e["event_type"], e["payload"]["agent_role"]) for e in tool_events] == [
        ("tool_invoked", "research"), ("tool_result_received", "research"),
        ("tool_invoked", "analysis"), ("tool_result_received", "analysis"),
    ]
    assert all(e["payload"]["success"] is True for e in tool_events[1::2])
    (metric,) = await env.fetch(
        "SELECT tool_call_count FROM execution_metrics "
        "WHERE workflow_id = $1::uuid AND agent_role = 'analysis'", wid)
    assert metric["tool_call_count"] == 1


# --------------------------------------------------------------------------- #
# Authentication and health on the assembled service
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_credentials_are_enforced_but_health_is_open(env, serve) -> None:
    server = await serve()
    some_id = str(uuid.uuid4())
    async with server.client(**{"X-API-Key": "wrong"}) as anonymous:
        for method, path in [
            ("POST", "/workflows"), ("GET", "/workflows"), ("GET", f"/workflows/{some_id}"),
            ("POST", f"/workflows/{some_id}/cancel"), ("POST", f"/workflows/{some_id}/resume"),
            ("POST", f"/workflows/{some_id}/restart"),
        ]:
            response = await anonymous.request(method, path, json={"workflow_type": PROCUREMENT})
            assert response.status_code == 401, (method, path)

        health = await anonymous.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "postgres": "ok", "redis": "ok"}

    with pytest.raises(InvalidStatus) as refused:
        async with connect(f"{server.ws}/{some_id}"):
            pass
    assert refused.value.response.status_code == 403

    async with server.client() as client:  # a valid key works
        assert (await client.get("/workflows")).status_code == 200


class CrashingAgent:
    """An agent whose code fails outright."""

    max_iterations = 10
    available_tools: list[str] = []

    def __init__(self, role: AgentRole) -> None:
        self.role = role

    async def execute(self, task_payload):
        raise RuntimeError("agent crashed")


@pytest.mark.asyncio
async def test_a_crashing_agent_fails_the_workflow_instead_of_hanging(env, serve) -> None:
    agents = default_agents()
    agents[AgentRole.ANALYSIS] = CrashingAgent(AgentRole.ANALYSIS)
    server = await serve(agents)

    async with server.client() as client:
        wid = await create(client)
        final = await wait_until_done(client, wid)
    assert final["status"] == "failed"
    assert final["current_node"] == "analysis"

    _state, events = await history(server, wid)
    assert events[-1]["event_type"] == "workflow_failed"
    assert "agent crashed" in events[-1]["payload"]["reason"]


@pytest.mark.asyncio
async def test_service_refuses_to_start_without_its_schema(env, monkeypatch) -> None:
    """Pointed at a schema the migration never ran in, start-up fails loudly."""
    empty = f"it_empty_{uuid.uuid4().hex[:8]}"
    admin = await asyncpg.connect(env.dsn)
    await admin.execute(f'CREATE SCHEMA "{empty}"')
    base = settings.database_url.split("?")[0]
    monkeypatch.setattr(settings, "database_url", f"{base}?search_path={empty}")
    try:
        server = Server(agents=None)
        with pytest.raises(RuntimeError, match="did not start"):
            await server.start()
    finally:
        await admin.execute(f'DROP SCHEMA "{empty}" CASCADE')
        await admin.close()


@pytest.mark.asyncio
async def test_health_reports_postgres_going_away(env, serve) -> None:
    server = await serve()
    await server.app.state.pg_pool.close()  # the database connection is lost

    async with server.client() as client:
        health = await client.get("/health")
    assert health.status_code == 503
    assert health.json() == {"status": "degraded", "postgres": "unreachable", "redis": "ok"}


@pytest.mark.asyncio
async def test_health_reports_an_unreachable_datastore(env, serve, monkeypatch) -> None:
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        dead_port = s.getsockname()[1]
    monkeypatch.setattr(settings, "redis_url", f"redis://127.0.0.1:{dead_port}/0")
    server = await serve()

    async with server.client() as client:
        health = await client.get("/health")
    assert health.status_code == 503
    assert health.json() == {"status": "degraded", "postgres": "ok", "redis": "unreachable"}
