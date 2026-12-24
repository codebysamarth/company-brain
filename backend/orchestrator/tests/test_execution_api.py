"""Phase 9 verification: the Execution API (Requirement 7, Properties 22-26).

Requests go through the real FastAPI router over an in-process ASGI transport, against
the live PostgreSQL and Redis instances (skipped when unreachable). Authentication
settings are fixed per test so the suite does not depend on the local .env.

Also covers resume and restart of failed workflows - agreed with the company beyond
Requirement 7.
"""
import asyncio
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
import pytest_asyncio
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings as hyp_settings
from hypothesis import strategies as st

from orchestrator.agents import AgentLoopEngine
from orchestrator.api import router
from orchestrator.config import settings
from orchestrator.context import ContextStore
from orchestrator.core import (
    AgentRegistry,
    InMemoryEventEmitter,
    Orchestrator,
    StatePersister,
)
from orchestrator.models.agent import AgentOutput, AgentRole
from orchestrator.models.workflow import (
    WorkflowStatus,
    WorkflowType,
    workflow_state_to_response,
)
from orchestrator.workflows import WORKFLOW_MODULES, all_workflow_definitions
from orchestrator.workflows.agents import default_agents

API_KEY = "test-api-key-7f3c9a"
JWT_SECRET = "test-jwt-secret-with-enough-length-0123456789"
PROCUREMENT = "procurement_justification"
NO_SUCH_ID = "00000000-0000-0000-0000-00000000dead"

HEALTH = [HealthCheck.function_scoped_fixture]


@pytest.fixture(autouse=True)
def auth_settings(monkeypatch):
    monkeypatch.setattr(settings, "api_keys", [API_KEY])
    monkeypatch.setattr(settings, "jwt_secret", JWT_SECRET)


def token(secret: str = JWT_SECRET, **claims) -> str:
    claims.setdefault("sub", "frontend")
    return jwt.encode(claims, secret, algorithm="HS256")


class BlockingAgent:
    """An agent that waits until released, keeping its workflow running."""

    max_iterations = 10
    available_tools: list[str] = []

    def __init__(self, role: AgentRole) -> None:
        self.role = role
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def execute(self, task_payload):
        self.started.set()
        await self.release.wait()
        return AgentOutput(result={}, reasoning="released", action="respond",
                           should_terminate=True)


def make_app(orchestrator) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.state.orchestrator = orchestrator
    return app


def client_for(app: FastAPI, **headers) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers
    )


@pytest_asyncio.fixture
async def make_api(pg_pool, redis_client):
    """Builds authenticated API clients over live datastores; cleans up afterwards."""
    started_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    built: list[tuple[httpx.AsyncClient, Orchestrator]] = []

    async def make(approved: bool = True, agents: dict | None = None):
        registry = AgentRegistry()
        for role, agent in (agents or default_agents(approved=approved)).items():
            registry.register(role, agent)
        orch = Orchestrator(
            agent_registry=registry,
            context_store=ContextStore(redis_client, pg_pool),
            state_persister=StatePersister(pg_pool),
            event_emitter=InMemoryEventEmitter(),
            redis_client=redis_client,
            loop_engine=AgentLoopEngine(),
            document_builders={
                wtype: module.build_output_document
                for wtype, module in WORKFLOW_MODULES.items()
            },
        )
        for definition in all_workflow_definitions():
            orch.register_workflow_definition(definition)
        client = client_for(make_app(orch), **{"X-API-Key": API_KEY})
        built.append((client, orch))
        return client, orch

    yield make

    for client, orch in built:
        runs = list(orch.active_runs.values())
        for task in runs:
            task.cancel()
        await asyncio.gather(*runs, return_exceptions=True)
        await client.aclose()
    async with pg_pool.acquire() as conn:
        ids = [
            str(r["workflow_id"])
            for r in await conn.fetch(
                "SELECT workflow_id FROM workflow_instances WHERE created_at >= $1",
                started_at,
            )
        ]
        for table in ("workflow_context", "agent_loop_logs", "workflow_instances"):
            await conn.execute(
                f"DELETE FROM {table} WHERE workflow_id = ANY($1::uuid[])", ids
            )
    for wid in ids:
        keys = [k async for k in redis_client.scan_iter(match=f"ctx:{wid}:*")]
        await redis_client.delete(*keys, f"ctxkeys:{wid}", f"searchkeys:{wid}")


async def finish(orch: Orchestrator, workflow_id: str) -> None:
    """Wait for a workflow's background run, if it is still going."""
    task = orch.active_runs.get(workflow_id)
    if task is not None:
        await task


async def create(client: httpx.AsyncClient, workflow_type: str = PROCUREMENT,
                 params: dict | None = None) -> dict:
    response = await client.post(
        "/workflows",
        json={"workflow_type": workflow_type, "input_parameters": params or {}},
    )
    assert response.status_code == 200, response.text
    return response.json()


# --------------------------------------------------------------------------- #
# Requirement 7.1 / 7.3 - create and trigger
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_create_returns_id_and_initial_status_within_two_seconds(make_api) -> None:
    client, orch = await make_api()

    started = time.perf_counter()
    body = await create(client, params={"amount_usd": 48000})
    elapsed = time.perf_counter() - started

    assert elapsed < 2.0
    assert body["status"] == WorkflowStatus.RUNNING.value
    assert body["workflow_type"] == PROCUREMENT
    uuid.UUID(body["workflow_id"])

    # ...and the workflow really runs, to completion, in the background.
    await finish(orch, body["workflow_id"])
    state = (await client.get(f"/workflows/{body['workflow_id']}")).json()
    assert state["status"] == WorkflowStatus.COMPLETED.value
    assert state["step_count"] == 3


@pytest.mark.asyncio
async def test_unknown_workflow_type_is_rejected(make_api) -> None:
    client, _ = await make_api()
    response = await client.post("/workflows", json={"workflow_type": "not_a_workflow"})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_unregistered_agent_role_is_rejected_without_an_instance(
    make_api, pg_pool
) -> None:
    agents = default_agents()
    del agents[AgentRole.ANALYSIS]
    client, _ = await make_api(agents=agents)

    async with pg_pool.acquire() as conn:
        before = await conn.fetchval("SELECT count(*) FROM workflow_instances")
    response = await client.post("/workflows", json={"workflow_type": PROCUREMENT})
    async with pg_pool.acquire() as conn:
        after = await conn.fetchval("SELECT count(*) FROM workflow_instances")

    assert response.status_code == 422
    assert "not registered" in response.json()["detail"]
    assert before == after


# --------------------------------------------------------------------------- #
# Property 22 - workflow creation produces unique instances
# --------------------------------------------------------------------------- #
@given(count=st.integers(min_value=2, max_value=12))
@hyp_settings(max_examples=5, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_22_concurrent_creations_get_unique_ids(
    make_api, pg_pool, count: int
) -> None:
    client, _ = await make_api()

    bodies = await asyncio.gather(*(create(client) for _ in range(count)))
    ids = [b["workflow_id"] for b in bodies]

    assert len(set(ids)) == count
    async with pg_pool.acquire() as conn:
        stored = await conn.fetchval(
            "SELECT count(*) FROM workflow_instances WHERE workflow_id = ANY($1::uuid[])",
            ids,
        )
    assert stored == count


# --------------------------------------------------------------------------- #
# Property 23 - workflow state retrieval consistency
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
@pytest.mark.parametrize("workflow_type", [w.value for w in WorkflowType])
async def test_property_23_get_returns_the_latest_persisted_state(
    make_api, workflow_type: str
) -> None:
    client, orch = await make_api()
    wid = (await create(client, workflow_type))["workflow_id"]
    await finish(orch, wid)

    stored = await orch.state_persister.load(wid)
    response = await client.get(f"/workflows/{wid}")

    assert response.status_code == 200
    assert response.json() == workflow_state_to_response(stored).model_dump(mode="json")

    # A later write is what the next GET returns.
    stored["current_node"] = "audited"
    await orch.state_persister.save(stored)
    assert (await client.get(f"/workflows/{wid}")).json()["current_node"] == "audited"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", [NO_SUCH_ID, "not-a-uuid"])
async def test_get_unknown_workflow_is_404(make_api, bad_id: str) -> None:
    client, _ = await make_api()
    assert (await client.get(f"/workflows/{bad_id}")).status_code == 404


# --------------------------------------------------------------------------- #
# Property 24 - workflow cancellation state transition
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_property_24_cancelled_workflow_makes_no_further_transitions(
    make_api, redis_client
) -> None:
    blocker = BlockingAgent(AgentRole.RESEARCH)
    agents = default_agents()
    agents[AgentRole.RESEARCH] = blocker
    client, orch = await make_api(agents=agents)

    wid = (await create(client))["workflow_id"]
    await asyncio.wait_for(blocker.started.wait(), timeout=5)

    response = await client.post(f"/workflows/{wid}/cancel")
    assert response.status_code == 200
    assert response.json()["status"] == WorkflowStatus.CANCELLED.value
    events_at_cancel = len(orch.event_emitter.events)

    # The agent finishing late changes nothing.
    blocker.release.set()
    await asyncio.sleep(0.2)
    state = (await client.get(f"/workflows/{wid}")).json()
    assert state["status"] == WorkflowStatus.CANCELLED.value
    assert state["step_count"] == 0
    assert len(orch.event_emitter.events) == events_at_cancel
    assert wid not in orch.active_runs

    # A stale copy of the running state cannot move it either.
    stale = await orch.state_persister.load(wid)
    stale["status"] = WorkflowStatus.RUNNING.value
    after = await orch.transition_state(wid, stale, {})
    assert after["status"] == WorkflowStatus.CANCELLED.value
    await orch.state_persister.save(stale)
    assert (await orch.state_persister.load(wid))["status"] == WorkflowStatus.CANCELLED.value

    # Cancellation starts the 30-day retention: the fast copy is cleared.
    assert not await redis_client.exists(f"ctxkeys:{wid}")


@pytest.mark.asyncio
async def test_only_running_workflows_can_be_cancelled(make_api) -> None:
    client, orch = await make_api()
    wid = (await create(client))["workflow_id"]
    await finish(orch, wid)

    assert (await client.post(f"/workflows/{wid}/cancel")).status_code == 409
    assert (await client.post(f"/workflows/{NO_SUCH_ID}/cancel")).status_code == 404
    assert (await client.post("/workflows/not-a-uuid/cancel")).status_code == 404


# --------------------------------------------------------------------------- #
# Property 25 - authentication enforcement
# --------------------------------------------------------------------------- #
ENDPOINTS = [
    ("POST", "/workflows", {"workflow_type": PROCUREMENT}),
    ("GET", f"/workflows/{NO_SUCH_ID}", None),
    ("POST", f"/workflows/{NO_SUCH_ID}/cancel", None),
    ("GET", "/workflows", None),
    ("POST", f"/workflows/{NO_SUCH_ID}/resume", None),
    ("POST", f"/workflows/{NO_SUCH_ID}/restart", None),
]
HEADER_TEXT = st.text(
    alphabet=st.characters(min_codepoint=33, max_codepoint=126), min_size=1, max_size=40
)
BAD_CREDENTIALS = st.one_of(
    st.just({}),
    HEADER_TEXT.filter(lambda s: s != API_KEY).map(lambda k: {"X-API-Key": k}),
    HEADER_TEXT.map(lambda t: {"Authorization": f"Bearer {t}"}),
    st.just({"Authorization": f"Bearer {token(secret='some-other-secret-0123456789abcdef')}"}),
    st.just({"Authorization": f"Bearer {token(exp=datetime.now(timezone.utc) - timedelta(minutes=5))}"}),
    st.just({"Authorization": "Bearer " + jwt.encode({"sub": "x"}, None, algorithm="none")}),
    st.just({"Authorization": f"Basic {API_KEY}"}),
    st.just({"X-API-Key": API_KEY.upper()}),
)


@given(endpoint=st.sampled_from(ENDPOINTS), headers=BAD_CREDENTIALS)
@hyp_settings(max_examples=120, deadline=None)
@pytest.mark.asyncio
async def test_property_25_requests_without_valid_credentials_are_rejected(
    endpoint, headers: dict
) -> None:
    """Rejected before any handler runs - so no orchestrator is even needed."""
    method, path, body = endpoint
    async with client_for(make_app(orchestrator=None), **headers) as client:
        response = await client.request(method, path, json=body)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [
        {"X-API-Key": API_KEY},
        {"Authorization": f"Bearer {token()}"},
        {"Authorization": f"Bearer {token(exp=datetime.now(timezone.utc) + timedelta(hours=1))}"},
    ],
)
async def test_valid_api_key_or_jwt_is_accepted(make_api, headers: dict) -> None:
    _, orch = await make_api()
    async with client_for(make_app(orch), **headers) as client:
        assert (await client.get("/workflows", params={"limit": 1})).status_code == 200


# --------------------------------------------------------------------------- #
# Property 26 - workflow list filter correctness
# --------------------------------------------------------------------------- #
WINDOW_START = datetime(2001, 1, 1, tzinfo=timezone.utc)
SEEDED = [
    # (type, status, created_at) - a grid no other test writes into (the year 2001).
    (list(WorkflowType)[i % 4].value, list(WorkflowStatus)[(i // 4) % 4].value,
     WINDOW_START + timedelta(days=i))
    for i in range(16)
]


@pytest_asyncio.fixture
async def seeded(pg_pool):
    ids = []
    async with pg_pool.acquire() as conn:
        for wtype, status, created in SEEDED:
            wid = str(uuid.uuid4())
            ids.append(wid)
            await conn.execute(
                """
                INSERT INTO workflow_instances
                    (workflow_id, workflow_type, workflow_version, status,
                     state_data, input_parameters, created_at, updated_at)
                VALUES ($1::uuid, $2, '1.0.0', $3, '{}'::jsonb, '{}'::jsonb, $4, $4)
                """,
                wid, wtype, status, created,
            )
    yield dict(zip(ids, SEEDED))
    async with pg_pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM workflow_instances WHERE workflow_id = ANY($1::uuid[])", ids
        )


DAY = st.integers(min_value=0, max_value=15)


@given(
    status=st.none() | st.sampled_from([s.value for s in WorkflowStatus]),
    workflow_type=st.none() | st.sampled_from([w.value for w in WorkflowType]),
    after=DAY,
    before=DAY,
)
@hyp_settings(max_examples=60, deadline=None, suppress_health_check=HEALTH)
@pytest.mark.asyncio
async def test_property_26_list_returns_exactly_the_matching_workflows(
    make_api, seeded, status, workflow_type, after: int, before: int
) -> None:
    client, _ = await make_api()
    created_after = WINDOW_START + timedelta(days=after)
    created_before = WINDOW_START + timedelta(days=before)
    params = {"created_after": created_after.isoformat(),
              "created_before": created_before.isoformat(), "limit": 500}
    if status:
        params["status"] = status
    if workflow_type:
        params["workflow_type"] = workflow_type

    response = await client.get("/workflows", params=params)
    assert response.status_code == 200
    returned = {row["workflow_id"]: row for row in response.json()}

    expected = {
        wid for wid, (wtype, wstatus, created) in seeded.items()
        if (status is None or wstatus == status)
        and (workflow_type is None or wtype == workflow_type)
        and created_after <= created <= created_before
    }
    assert set(returned) == expected
    for row in returned.values():
        assert status is None or row["status"] == status
        assert workflow_type is None or row["workflow_type"] == workflow_type


@pytest.mark.asyncio
async def test_list_is_newest_first_and_paginates(make_api, seeded) -> None:
    client, _ = await make_api()
    window = {"created_after": WINDOW_START.isoformat(),
              "created_before": (WINDOW_START + timedelta(days=15)).isoformat()}

    everything = (await client.get("/workflows", params={**window, "limit": 500})).json()
    pages = [
        (await client.get("/workflows", params={**window, "limit": 5, "offset": o})).json()
        for o in (0, 5, 10, 15)
    ]

    assert [r["workflow_id"] for page in pages for r in page] == [
        r["workflow_id"] for r in everything
    ]
    created = [r["created_at"] for r in everything]
    assert created == sorted(created, reverse=True)
    assert (await client.get("/workflows", params={"limit": 0})).status_code == 422
    assert (await client.get("/workflows", params={"status": "nope"})).status_code == 422


# --------------------------------------------------------------------------- #
# Resume or restart a failed workflow (agreed addition beyond Requirement 7)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_resume_continues_a_failed_workflow_with_fresh_loop_counts(make_api) -> None:
    client, orch = await make_api(approved=False)
    wid = (await create(client))["workflow_id"]
    await finish(orch, wid)
    stopped = (await client.get(f"/workflows/{wid}")).json()
    assert stopped["status"] == WorkflowStatus.FAILED.value
    assert stopped["step_count"] == 6  # loop limit reached

    response = await client.post(f"/workflows/{wid}/resume")
    assert response.status_code == 200
    assert response.json()["status"] == WorkflowStatus.RUNNING.value
    await finish(orch, wid)

    state = await orch.state_persister.load(wid)
    # The stalled analysis step re-ran, then two fresh loop-backs before stopping again.
    assert state["status"] == WorkflowStatus.FAILED.value
    assert state["step_count"] == 11
    assert state["context"]["loop_counts"] == {"analysis->research": 2}


@pytest.mark.asyncio
async def test_restart_starts_a_new_instance_with_the_same_inputs(make_api) -> None:
    client, orch = await make_api(approved=False)
    old = (await create(client, params={"amount_usd": 48000}))["workflow_id"]
    await finish(orch, old)

    response = await client.post(f"/workflows/{old}/restart")
    assert response.status_code == 200
    new = response.json()["workflow_id"]
    assert new != old
    assert response.json()["status"] == WorkflowStatus.RUNNING.value
    assert await orch.state_persister.load_input_parameters(new) == {"amount_usd": 48000}

    await finish(orch, new)
    assert (await client.get(f"/workflows/{old}")).json()["step_count"] == 6
    assert (await client.get(f"/workflows/{new}")).json()["status"] == WorkflowStatus.FAILED.value


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["resume", "restart"])
async def test_only_failed_workflows_can_be_resumed_or_restarted(
    make_api, action: str
) -> None:
    client, orch = await make_api()
    completed = (await create(client))["workflow_id"]
    await finish(orch, completed)

    blocker = BlockingAgent(AgentRole.RESEARCH)
    agents = default_agents()
    agents[AgentRole.RESEARCH] = blocker
    blocked_client, _ = await make_api(agents=agents)
    running = (await create(blocked_client))["workflow_id"]
    await asyncio.wait_for(blocker.started.wait(), timeout=5)
    cancelled = running
    assert (await blocked_client.post(f"/workflows/{running}/{action}")).status_code == 409
    await blocked_client.post(f"/workflows/{running}/cancel")

    assert (await client.post(f"/workflows/{completed}/{action}")).status_code == 409
    assert (await client.post(f"/workflows/{cancelled}/{action}")).status_code == 409
    assert (await client.post(f"/workflows/{NO_SUCH_ID}/{action}")).status_code == 404
