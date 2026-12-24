"""
Chaos injection shared by every simulated source API.

Each source has its own `failure_rate` in `simulation_config`. When a
source endpoint is hit, `maybe_fail` rolls the dice and, on a hit, raises
one of three failure modes that a real corporate API can plausibly exhibit
and that the ETL Pipeline's extraction stage is explicitly required to
handle (Requirement 1.4: retry up to 3 times with exponential backoff on
an unreachable source):

  * timeout       — sleeps past a sane client timeout, then still errors
  * http_500      — immediate 503 (source temporarily unavailable)
  * malformed_json — 200 OK but a body that won't parse as expected

This is what makes the sandbox actually useful for testing Team 1a's retry
logic, not just for generating happy-path fixtures.
"""
from __future__ import annotations

import random
import time

from fastapi import HTTPException, Response
from sqlalchemy.orm import Session

from app.models import ChaosEventLog, SimulationConfig


def get_failure_rate(db: Session, source_type: str) -> float:
    cfg = db.get(SimulationConfig, source_type)
    return cfg.failure_rate if cfg else 0.0


def maybe_fail(db: Session, source_type: str, endpoint: str) -> Response | None:
    """Returns a malformed-body Response to short-circuit the caller with,
    raises HTTPException for the other two modes, or returns None if no
    failure was injected this call."""
    rate = get_failure_rate(db, source_type)
    if rate <= 0 or random.random() >= rate:
        return None

    event_type = random.choice(["timeout", "http_500", "malformed_json"])
    db.add(ChaosEventLog(source_type=source_type, endpoint=endpoint, event_type=event_type))
    db.commit()

    if event_type == "timeout":
        time.sleep(6)  # long enough to trip a sane client-side timeout
        raise HTTPException(status_code=504, detail="Simulated upstream timeout")
    if event_type == "http_500":
        raise HTTPException(status_code=503, detail="Simulated source system unavailable")
    # malformed_json: valid HTTP 200 but a body that breaks the expected schema
    return Response(content="{not: valid json,,,", media_type="application/json", status_code=200)
