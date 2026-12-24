"""Phase 10 verification: the Monitoring API (Requirement 8, Properties 27-30).

Two layers of test, both against the live PostgreSQL instance (skipped when unreachable):

* the properties run the real handler over an in-process fake WebSocket, so Hypothesis
  can try many shapes quickly;
* end-to-end tests serve the real route with uvicorn on a local port and connect with a
  real WebSocket client on the same event loop - proving the wire behaviour, the
  handshake refusal and the 500 ms delivery budget.
"""
import asyncio
import json
import socket
import time
import uuid
from datetime import datetime, timezone

import httpx
import jwt
import pytest
import pytest_asyncio
import uvicorn
from fastapi import FastAPI, WebSocketDisconnect
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from orchestrator.agents import AgentLoopEngine, ScriptedAgent
from orchestrator.config import settings
from orchestrator.core import AgentRegistry, InMemoryEventEmitter, Orchestrator, StatePersister
from orchestrator.models.agent import AgentOutput, AgentRole, TaskPayload
from orchestrator.models.events import MonitoringEvent, MonitoringEventType
from orchestrator.models.tool import ToolCategory, ToolDefinition
from orchestrator.models.workflow import WorkflowStatus
from orchestrator.monitoring import EventStore, MonitoringAPI
from orchestrator.monitoring import router as monitoring_router
from orchestrator.tools import SearchAPIClient, ToolRegistry, mock_search_transport, register_search_tool
from orchestrator.workflows import all_workflow_definitions
from orchestrator.workflows.agents import default_agents

API_KEY = "test-api-key-monitoring"
JWT_SECRET = "test-jwt-secret-for-monitoring-0123456789"
HEALTH = [HealthCheck.function_scoped_fixture]
LIFECYCLE = {
    MonitoringEventType.AGENT_STARTED,
    MonitoringEventType.AGENT_COMPLETED,
    MonitoringEventType.TOOL_INVOKED,
    MonitoringEventType.TOOL_RESULT_RECEIVED,
    MonitoringEventType.STATE_TRANSITIONED,
    MonitoringEventType.WORKFLOW_COMPLETED,
    MonitoringEventType.WORKFLOW_FAILED,
}


@pytest.fixture(autouse=True)
def auth_settings(monkeypatch):
    monkeypatch.setattr(settings, "api_keys", [API_KEY])
    monkeypatch.setattr(settings, "jwt_secret", JWT_SECRET)


async def until(condition, timeout: float = 3.0) -> None:
    deadline = time.perf_counter() + timeout
    while not condition():
        if time.perf_counter() > deadline:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(0.005)


class FakeWebSocket:
    """Just enough of Starlette's WebSocket for the handler, recording what is sent."""

    def __init__(self, headers: dict | None = None, query: dict | None = None) -> None:
        self.headers = {"x-api-key": API_KEY} if headers is None else headers
        self.query_params = query or {}
        self.sent: list[dict] = []
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.accepted = False
        self.close_code: int | None = None
        self.on_send = None

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.close_code = code

    async def send_json(self, data: dict) -> None:
        if self.on_send is not None:
            await self.on_send(data)
        self.sent.append(data)

    async def receive_text(self) -> str:
        message = await self.inbox.get()
        if message is None:
            raise WebSocketDisconnect(1000)
        return message

    def say(self, payload: dict) -> None:
        self.inbox.put_nowait(json.dumps(payload))

    def hang_up(self) -> None:
        self.inbox.put_nowait(None)

    @property
    def events(self) -> list[dict]:
        return [m for m in self.sent if "event_type" in m]


def state(workflow_id: str) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "workflow_id": workflow_id, "workflow_type": "procurement_justification",
        "workflow_version": "1.0.0", "current_node": "research", "status": "running",
        "context": {}, "agent_outputs": {}, "step_count": 0,
        "created_at": now, "updated_at": now,
    }


def event(workflow_id: str, n: int = 0) -> MonitoringEvent:
    return MonitoringEvent(
        event_type=MonitoringEventType.STATE_TRANSITIONED,
        workflow_id=workflow_id,
        payload={"from_node": "research", "to_node": "analysis", "n": n},
    )


@pytest_asyncio.fixture
async def monitoring(pg_pool):
    """A MonitoringAPI over live PostgreSQL, plus a factory for workflow rows."""
    api = MonitoringAPI(EventStore(pg_pool), StatePersister(pg_pool))
    created: list[str] = []

    async def new_workflow() -> str:
        wid = str(uuid.uuid4())
        await api.state_persister.create(state(wid), {})
        created.append(wid)
        return wid

    api.new_workflow = new_workflow
    yield api
    async with pg_pool.acquire() as conn:
        for table in ("monitoring_events", "workflow_context", "workflow_instances"):
            await conn.execute(
                f"DELETE FROM {table} WHERE workflow_id = ANY($1::uuid[])", created
            )


async def subscribe(api: MonitoringAPI, workflow_id: str, ws: FakeWebSocket | None = None):
    ws = ws or FakeWebSocket()
    task = asyncio.create_task(api.websocket_handler(ws, workflow_id))
    await until(lambda: ws.sent or ws.close_code is not None)
    return ws, task


async def hang_up(*pairs) -> None:
    for ws, task in pairs:
        ws.hang_up()
    await asyncio.gather(*(task for _ws, task in pairs))


# --------------------------------------------------------------------------- #
# Property 27 - broadcast to all subscribers
# --------------------------------------------------------------------------- #
@given(clients=st.integers(min_value=1, max_value=5), events=st.integers(min_value=1, max_value=8))
@hyp_settings(max_examples=15, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_27_every_subscriber_receives_every_event(
    monitoring, clients: int, events: int
) -> None:
    watched, other = await monitoring.new_workflow(), await monitoring.new_workflow()
    subscribers = [await subscribe(monitoring, watched) for _ in range(clients)]
    bystander = await subscribe(monitoring, other)

    emitted = [event(watched, n) for n in range(events)]
    for e in emitted:
        await monitoring.emit_event(e)
    await until(lambda: all(len(ws.events) == events for ws, _ in subscribers))

    for ws, _task in subscribers:
        assert [m["event_id"] for m in ws.events] == [e.event_id for e in emitted]
    assert bystander[0].events == []  # another workflow's clients hear nothing

    await hang_up(*subscribers, bystander)
    assert monitoring.connections == {}


@pytest.mark.asyncio
async def test_events_are_stored_before_they_are_broadcast(monitoring, pg_pool) -> None:
    wid = await monitoring.new_workflow()
    stored_at_send: list[bool] = []

    async def check_store(message: dict) -> None:
        if "event_type" in message:
            async with pg_pool.acquire() as conn:
                stored_at_send.append(await conn.fetchval(
                    "SELECT count(*) = 1 FROM monitoring_events WHERE event_id = $1::uuid",
                    message["event_id"],
                ))

    ws = FakeWebSocket()
    ws.on_send = check_store
    ws, task = await subscribe(monitoring, wid, ws)
    for n in range(5):
        await monitoring.emit_event(event(wid, n))
    await until(lambda: len(ws.events) == 5)

    assert stored_at_send == [True] * 5
    await hang_up((ws, task))


@pytest.mark.asyncio
async def test_stored_timestamps_strictly_increase(monitoring) -> None:
    """Even events stamped with the same instant are stored in emission order."""
    wid = await monitoring.new_workflow()
    same_instant = datetime.now(timezone.utc)
    emitted = [event(wid, n) for n in range(25)]
    for e in emitted:
        e.timestamp = same_instant
        await monitoring.emit_event(e)

    stored = await monitoring.event_store.get_events_after(wid, None)
    assert [e.event_id for e in stored] == [e.event_id for e in emitted]
    stamps = [e.timestamp for e in stored]
    assert all(a < b for a, b in zip(stamps, stamps[1:]))
    assert [e.timestamp for e in emitted] == stamps  # clients see the stored time


# --------------------------------------------------------------------------- #
# Property 28 - monitoring event type coverage
# --------------------------------------------------------------------------- #
def searching_analysis_agent(approved: bool) -> ScriptedAgent:
    return ScriptedAgent(
        AgentRole.ANALYSIS,
        [
            AgentOutput(result={"tool_input": {"query": "GPU market pricing"}},
                        reasoning="check the market", action="search_api"),
            AgentOutput(result={"approved": approved, "cost_analysis": {}},
                        reasoning="decided", action="respond", should_terminate=True),
        ],
        available_tools=["search_api"],
    )


async def run_procurement(monitoring: MonitoringAPI, approved: bool) -> str:
    tools = ToolRegistry()
    register_search_tool(tools, SearchAPIClient(
        base_url="http://search.test",
        http_client=httpx.AsyncClient(transport=mock_search_transport()),
    ))
    agents = AgentRegistry()
    for role, agent in default_agents(approved=approved).items():
        agents.register(role, agent)
    agents.register(AgentRole.ANALYSIS, searching_analysis_agent(approved))

    orch = Orchestrator(
        agent_registry=agents, tool_registry=tools,
        state_persister=monitoring.state_persister, event_emitter=monitoring,
    )
    for definition in all_workflow_definitions():
        orch.register_workflow_definition(definition)
    wid = await orch.instantiate_workflow("procurement_justification", {})
    await orch.run_workflow(wid)
    return wid


@pytest.mark.asyncio
@pytest.mark.parametrize("approved", [True, False])
async def test_property_28_every_lifecycle_occurrence_emits_its_event_type(
    monitoring, pg_pool, approved: bool
) -> None:
    wid = await run_procurement(monitoring, approved)
    try:
        types = [e.event_type for e in await monitoring.event_store.get_events_after(wid, None)]
        expected = LIFECYCLE - {
            MonitoringEventType.WORKFLOW_FAILED if approved
            else MonitoringEventType.WORKFLOW_COMPLETED
        }
        assert set(types) == expected
        # A tool call is announced before its result.
        assert types.index(MonitoringEventType.TOOL_INVOKED) < types.index(
            MonitoringEventType.TOOL_RESULT_RECEIVED
        )
        assert types[-1] == (
            MonitoringEventType.WORKFLOW_COMPLETED if approved
            else MonitoringEventType.WORKFLOW_FAILED
        )
    finally:
        async with pg_pool.acquire() as conn:
            await conn.execute("DELETE FROM monitoring_events WHERE workflow_id = $1::uuid", wid)
            await conn.execute("DELETE FROM workflow_instances WHERE workflow_id = $1::uuid", wid)


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_loop_engine_announces_tool_calls_and_results(fails: bool) -> None:
    tools = ToolRegistry()

    def handler(**kwargs):
        if fails:
            raise RuntimeError("down")
        return {"ok": True}

    tools.register(
        ToolDefinition(name="lookup", description="d", category=ToolCategory.DATABASE,
                       input_schema={"type": "object"}, output_schema={"type": "object"}),
        handler=handler,
    )
    emitter = InMemoryEventEmitter()
    agent = ScriptedAgent(
        AgentRole.RESEARCH,
        [AgentOutput(result={}, reasoning="r", action="lookup", should_terminate=True)],
        available_tools=["lookup"],
    )
    payload = TaskPayload(workflow_id="wf-1", step_id="research",
                          task_type="procurement_justification", agent_role=AgentRole.RESEARCH)

    await AgentLoopEngine(tool_registry=tools, event_emitter=emitter).run(agent, payload)

    invoked, received = emitter.events
    assert invoked.event_type is MonitoringEventType.TOOL_INVOKED
    assert received.event_type is MonitoringEventType.TOOL_RESULT_RECEIVED
    assert invoked.payload == {"tool_name": "lookup", "agent_role": "research", "step_id": "research"}
    assert received.payload["success"] is (not fails)
    assert ("error_type" in received.payload) is fails


# --------------------------------------------------------------------------- #
# Property 29 - initial state delivery
# --------------------------------------------------------------------------- #
@given(concurrent_events=st.integers(min_value=0, max_value=10))
@hyp_settings(max_examples=15, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_29_first_message_is_the_current_state(
    monitoring, concurrent_events: int
) -> None:
    """Even with events firing while the client connects, the state comes first."""
    wid = await monitoring.new_workflow()

    async def emit_many():
        for n in range(concurrent_events):
            await monitoring.emit_event(event(wid, n))

    ws = FakeWebSocket()
    task = asyncio.create_task(monitoring.websocket_handler(ws, wid))
    await emit_many()
    await until(lambda: ws.sent)

    first = ws.sent[0]
    assert "event_type" not in first
    assert first["workflow_id"] == wid
    assert first["status"] == WorkflowStatus.RUNNING.value
    assert all("event_type" in m for m in ws.sent[1:])
    await hang_up((ws, task))


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", [str(uuid.uuid4()), "not-a-uuid"])
async def test_unknown_workflow_is_closed_with_4404(monitoring, bad_id: str) -> None:
    ws = FakeWebSocket()
    await monitoring.websocket_handler(ws, bad_id)
    assert ws.close_code == 4404
    assert ws.sent == []
    assert monitoring.connections == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers,query",
    [
        ({}, {}),
        ({"x-api-key": "wrong"}, {}),
        ({"authorization": "Bearer not-a-jwt"}, {}),
        ({}, {"token": jwt.encode({"sub": "x"}, "wrong-secret-0123456789abcdef", algorithm="HS256")}),
    ],
)
async def test_connections_without_valid_credentials_are_refused(
    monitoring, headers, query
) -> None:
    wid = await monitoring.new_workflow()
    ws = FakeWebSocket(headers=headers, query=query)
    await monitoring.websocket_handler(ws, wid)
    assert ws.accepted is False
    assert ws.sent == []


# --------------------------------------------------------------------------- #
# Property 30 - replay on reconnection
# --------------------------------------------------------------------------- #
@given(data=st.data())
@hyp_settings(max_examples=20, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_30_reconnecting_client_receives_every_missed_event_in_order(
    monitoring, data
) -> None:
    wid = await monitoring.new_workflow()
    total = data.draw(st.integers(min_value=1, max_value=10), label="events")
    emitted = [event(wid, n) for n in range(total)]
    for e in emitted:
        await monitoring.emit_event(e)
    seen = data.draw(st.integers(min_value=0, max_value=total - 1), label="last seen")

    ws, task = await subscribe(monitoring, wid)
    ws.say({"last_event_id": emitted[seen].event_id})
    missed = [e.event_id for e in emitted[seen + 1:]]
    await until(lambda: len(ws.events) == len(missed))

    # Live streaming resumes after the replay.
    live = event(wid, 99)
    await monitoring.emit_event(live)
    await until(lambda: len(ws.events) == len(missed) + 1)

    assert [m["event_id"] for m in ws.events] == missed + [live.event_id]
    await hang_up((ws, task))


@pytest.mark.asyncio
async def test_unrecognised_cursor_replays_the_whole_history(monitoring) -> None:
    wid = await monitoring.new_workflow()
    emitted = [event(wid, n) for n in range(3)]
    for e in emitted:
        await monitoring.emit_event(e)

    ws, task = await subscribe(monitoring, wid)
    ws.say({"last_event_id": str(uuid.uuid4())})
    await until(lambda: len(ws.events) == 3)

    # Asking again repeats nothing the client already has; junk messages are ignored.
    ws.say({"last_event_id": "not-a-uuid"})
    ws.inbox.put_nowait("{not json")
    await asyncio.sleep(0.1)
    assert [m["event_id"] for m in ws.events] == [e.event_id for e in emitted]
    await hang_up((ws, task))


# --------------------------------------------------------------------------- #
# End to end over a real WebSocket
# --------------------------------------------------------------------------- #
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest_asyncio.fixture
async def live_server(monitoring):
    app = FastAPI()
    app.include_router(monitoring_router)
    app.state.monitoring_api = monitoring
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, lifespan="off", log_level="warning",
    ))
    serving = asyncio.create_task(server.serve())
    await until(lambda: server.started, timeout=10)
    yield f"ws://127.0.0.1:{port}/ws/workflows"
    server.should_exit = True
    await serving


@pytest.mark.asyncio
async def test_real_socket_streams_state_then_events_within_500ms(
    monitoring, live_server
) -> None:
    wid = await monitoring.new_workflow()
    async with connect(f"{live_server}/{wid}", additional_headers={"X-API-Key": API_KEY}) as a, \
               connect(f"{live_server}/{wid}?api_key={API_KEY}") as b:
        for client in (a, b):
            assert json.loads(await client.recv())["workflow_id"] == wid

        sent_at = time.perf_counter()
        emitted = event(wid)
        await monitoring.emit_event(emitted)
        for client in (a, b):
            received = json.loads(await asyncio.wait_for(client.recv(), timeout=0.5))
            assert received["event_id"] == emitted.event_id
        assert time.perf_counter() - sent_at < 0.5


@pytest.mark.asyncio
async def test_real_socket_reconnects_and_replays_what_it_missed(
    monitoring, live_server
) -> None:
    wid = await monitoring.new_workflow()
    url = f"{live_server}/{wid}?token={jwt.encode({'sub': 'ui'}, JWT_SECRET, algorithm='HS256')}"

    async with connect(url) as first:
        await first.recv()  # state
        seen = event(wid, 0)
        await monitoring.emit_event(seen)
        assert json.loads(await first.recv())["event_id"] == seen.event_id

    missed = [event(wid, n) for n in (1, 2, 3)]
    for e in missed:
        await monitoring.emit_event(e)

    async with connect(url) as second:
        await second.recv()  # state
        await second.send(json.dumps({"last_event_id": seen.event_id}))
        replayed = [json.loads(await second.recv())["event_id"] for _ in missed]
    assert replayed == [e.event_id for e in missed]


@pytest.mark.asyncio
async def test_real_socket_refuses_bad_credentials_and_unknown_workflows(
    monitoring, live_server
) -> None:
    wid = await monitoring.new_workflow()
    with pytest.raises(InvalidStatus) as refused:
        async with connect(f"{live_server}/{wid}"):
            pass
    assert refused.value.response.status_code == 403

    async with connect(f"{live_server}/{uuid.uuid4()}",
                       additional_headers={"Authorization": f"Bearer {jwt.encode({'sub': 'ui'}, JWT_SECRET, algorithm='HS256')}"}) as ws:
        with pytest.raises(ConnectionClosed) as closed:
            await ws.recv()
    assert closed.value.rcvd.code == 4404
