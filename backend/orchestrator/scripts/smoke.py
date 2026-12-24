"""Phase 1 smoke test: confirm PostgreSQL and Redis are reachable.

Run after `docker compose up -d` (or against any local Postgres/Redis):
    python scripts/smoke.py
Exits 0 only if both datastores respond.
"""
from __future__ import annotations

import asyncio

import asyncpg
import redis.asyncio as redis

from orchestrator.config import settings


async def main() -> None:
    ok = True

    try:
        conn = await asyncpg.connect(settings.asyncpg_dsn)
        value = await conn.fetchval("SELECT 1")
        await conn.close()
        print(f"[OK]   PostgreSQL reachable (SELECT 1 -> {value})")
    except Exception as exc:  # noqa: BLE001 - smoke test reports any failure
        ok = False
        print(f"[FAIL] PostgreSQL unreachable: {exc}")

    try:
        client = redis.from_url(settings.redis_url)
        pong = await client.ping()
        await client.aclose()
        print(f"[OK]   Redis reachable (PING -> {pong})")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] Redis unreachable: {exc}")

    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    asyncio.run(main())
