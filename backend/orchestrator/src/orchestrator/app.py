"""Application assembly (Phase 12): the composition root.

Builds every component once, in dependency order, inside the FastAPI lifespan, and
mounts the Execution API and the Monitoring WebSocket:

    PostgreSQL pool + Redis client
      -> Tool Registry -> Context Store -> Search API tool
      -> State persister -> Event store + Monitoring API
      -> Metrics store + Bottleneck detector
      -> Agent registry -> Agent loop engine -> Orchestrator
      -> workflow definitions registered (and recorded) -> interrupted workflows marked

Run with ``uvicorn orchestrator.app:app`` (``make run`` / ``.\\tasks.ps1 run``).
Configuration comes from ``orchestrator.config`` (``.env``). CORS origins and the
interactive docs are configurable for exposure through a Cloudflare Tunnel; credentials
that are unsafe to expose are reported at start-up.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import asyncpg
import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from orchestrator.agents import AgentLoopEngine
from orchestrator.api import router as execution_router
from orchestrator.config import secret_warnings, settings
from orchestrator.context import ContextStore
from orchestrator.core import AgentRegistry, Orchestrator, StatePersister
from orchestrator.metrics import BottleneckDetector, MetricsStore
from orchestrator.monitoring import EventStore, MonitoringAPI
from orchestrator.monitoring import router as monitoring_router
from orchestrator.tools import ToolRegistry, build_search_client, register_search_tool
from orchestrator.workflows import WORKFLOW_MODULES, all_workflow_definitions
from orchestrator.workflows.agents import default_agents

logger = logging.getLogger("orchestrator")


def create_app(agents: dict | None = None) -> FastAPI:
    """The assembled service.

    ``agents`` maps each role to its agent; by default the deterministic agents of the
    four business workflows.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        for warning in secret_warnings(settings):
            logger.warning("Unsafe credentials: %s - do not expose this service publicly", warning)
        # Datastores first: every other component depends on them.
        pg_pool = await asyncpg.create_pool(settings.asyncpg_dsn)
        redis_client = aioredis.from_url(settings.redis_url)

        tool_registry = ToolRegistry()
        context_store = ContextStore(redis_client, pg_pool)
        # Team 1A's Search API, or the local stand-in of its contract (SEARCH_API_MOCK).
        search_client = build_search_client(context_store)
        register_search_tool(tool_registry, search_client)

        state_persister = StatePersister(pg_pool)
        monitoring_api = MonitoringAPI(EventStore(pg_pool), state_persister)
        bottleneck_detector = BottleneckDetector(
            MetricsStore(pg_pool), event_emitter=monitoring_api
        )

        agent_registry = AgentRegistry()
        for role, agent in (agents if agents is not None else default_agents()).items():
            agent_registry.register(role, agent)

        loop_engine = AgentLoopEngine(
            tool_registry=tool_registry, pg_pool=pg_pool, event_emitter=monitoring_api
        )
        orchestrator = Orchestrator(
            agent_registry=agent_registry,
            tool_registry=tool_registry,
            context_store=context_store,
            state_persister=state_persister,
            event_emitter=monitoring_api,
            bottleneck_detector=bottleneck_detector,
            loop_engine=loop_engine,
            redis_client=redis_client,
            document_builders={
                workflow_type: module.build_output_document
                for workflow_type, module in WORKFLOW_MODULES.items()
            },
        )
        try:
            for definition in all_workflow_definitions():
                orchestrator.register_workflow_definition(definition)
                await state_persister.record_definition(definition)
            # Runs left "running" by a previous process are no longer driven.
            await orchestrator.fail_interrupted_workflows()
        except BaseException:
            await _close(search_client, redis_client, pg_pool)
            raise

        app.state.pg_pool = pg_pool
        app.state.redis_client = redis_client
        app.state.tool_registry = tool_registry
        app.state.orchestrator = orchestrator
        app.state.monitoring_api = monitoring_api
        app.state.bottleneck_detector = bottleneck_detector
        try:
            yield
        finally:
            runs = list(orchestrator.active_runs.values())
            for run in runs:
                run.cancel()
            for run in runs:
                try:
                    await run
                except BaseException:  # noqa: BLE001 - shutting down regardless
                    pass
            await _close(search_client, redis_client, pg_pool)

    docs = settings.api_docs_enabled
    app = FastAPI(
        title="Multi-Agent Orchestration API",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    if settings.cors_allow_origins:
        # Browser clients on other origins (e.g. Team 1c's frontend through the tunnel).
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allow_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["X-API-Key", "Authorization", "Content-Type"],
        )
    app.include_router(execution_router)
    app.include_router(monitoring_router)

    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        """Whether PostgreSQL and Redis are reachable (no credentials needed)."""
        checks: dict[str, Any] = {"postgres": "ok", "redis": "ok"}
        try:
            async with request.app.state.pg_pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
        except Exception:  # noqa: BLE001 - reported, not raised
            checks["postgres"] = "unreachable"
        try:
            await request.app.state.redis_client.ping()
        except Exception:  # noqa: BLE001
            checks["redis"] = "unreachable"
        healthy = all(value == "ok" for value in checks.values())
        return JSONResponse(
            {"status": "ok" if healthy else "degraded", **checks},
            status_code=200 if healthy else 503,
        )

    return app


async def _close(search_client, redis_client, pg_pool) -> None:
    await search_client.aclose()
    await redis_client.aclose()
    await pg_pool.close()


app = create_app()
