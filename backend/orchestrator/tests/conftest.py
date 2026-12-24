"""Shared test fixtures.

The Context Store is an I/O component, so its tests run against the real Redis and
PostgreSQL instances the project uses. Tests are skipped rather than failed when a
datastore is not reachable, so the rest of the suite still runs anywhere.
"""
from __future__ import annotations

import uuid

import asyncpg
import pytest
import pytest_asyncio
import redis.asyncio as aioredis

from orchestrator.config import settings


async def _redis_available() -> bool:
    try:
        client = aioredis.from_url(settings.redis_url)
        await client.ping()
        await client.aclose()
        return True
    except Exception:  # noqa: BLE001 - availability probe
        return False


async def _postgres_available() -> bool:
    try:
        conn = await asyncpg.connect(settings.asyncpg_dsn)
        await conn.fetchval("SELECT 1")
        await conn.close()
        return True
    except Exception:  # noqa: BLE001 - availability probe
        return False


@pytest.fixture(autouse=True)
def _local_search_api(monkeypatch):
    """Tests never call a real Search API, whatever .env points at (e.g. Team 1a's tunnel)."""
    monkeypatch.setattr(settings, "search_api_mock", True)
    monkeypatch.setattr(settings, "search_api_url", "http://localhost:9001")
    monkeypatch.setattr(settings, "search_api_path", "/search")
    monkeypatch.setattr(settings, "search_api_auth_header", "Authorization")
    monkeypatch.setattr(settings, "search_api_key", "")
    monkeypatch.setattr(settings, "search_top_k", None)


@pytest_asyncio.fixture
async def redis_client():
    if not await _redis_available():
        pytest.skip("Redis is not reachable")
    client = aioredis.from_url(settings.redis_url)
    yield client
    await client.aclose()


@pytest_asyncio.fixture
async def pg_pool():
    if not await _postgres_available():
        pytest.skip("PostgreSQL is not reachable")
    pool = await asyncpg.create_pool(settings.asyncpg_dsn, min_size=1, max_size=4)
    yield pool
    await pool.close()


@pytest_asyncio.fixture
async def workflow_id(pg_pool):
    """A real workflow_instances row, since workflow_context references it.

    The row and everything referencing it are removed after the test.
    """
    wid = str(uuid.uuid4())
    async with pg_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO workflow_instances
                (workflow_id, workflow_type, workflow_version, status,
                 state_data, input_parameters)
            VALUES ($1::uuid, 'procurement_justification', '1.0.0', 'running',
                    '{}'::jsonb, '{}'::jsonb)
            """,
            wid,
        )
    yield wid
    async with pg_pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM workflow_context WHERE workflow_id = $1::uuid", wid
        )
        await conn.execute(
            "DELETE FROM workflow_instances WHERE workflow_id = $1::uuid", wid
        )


@pytest_asyncio.fixture
async def store(redis_client, pg_pool, workflow_id):
    """A ContextStore with the Redis keys for this workflow cleaned up afterwards."""
    from orchestrator.context import ContextStore

    instance = ContextStore(redis_client, pg_pool)
    yield instance
    keys = [k async for k in redis_client.scan_iter(match=f"ctx:{workflow_id}:*")]
    keys += [k async for k in redis_client.scan_iter(match=f"search:{workflow_id}:*")]
    await redis_client.delete(*keys, f"ctxkeys:{workflow_id}", f"searchkeys:{workflow_id}")
