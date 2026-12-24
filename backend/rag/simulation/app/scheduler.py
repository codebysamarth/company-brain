"""
Background scheduling.

Two kinds of jobs:

1. Per-source "trickle" generation — one APScheduler interval job per
   source_type (email / messaging / ticketing), each reading its own
   cadence and batch size from `simulation_config` at run time. This is
   what makes "continuous simulation" possible: leave it running and new
   documents keep showing up, the way a real company keeps producing them.

2. The 24-hour auto-export job — mirrors the behaviour described in the
   brief ("every 24 hours the ingestion pipeline drains the simulated
   store"): pushes every pending (unexported) record to the configured
   downstream ingestion endpoint, exactly like /bridge/export-batch does
   on demand.

Jobs are re-synced (added/removed/rescheduled) whenever the control API
changes a config row, so the dashboard's toggles take effect immediately
without an app restart.
"""
from __future__ import annotations

import logging
import random

from apscheduler.schedulers.background import BackgroundScheduler

from app.bridge import run_export_batch
from app.config import settings
from app.database import session_scope
from app.generators.email_gen import generate_emails
from app.generators.personas import ensure_persona_pool
from app.generators.slack_gen import generate_slack_messages
from app.generators.ticket_gen import generate_tickets
from app.models import SimulationConfig

logger = logging.getLogger("simulation.scheduler")

scheduler = BackgroundScheduler()

_GENERATORS = {
    "email": generate_emails,
    "messaging": generate_slack_messages,
    "ticketing": generate_tickets,
}


def _run_generation(source_type: str) -> None:
    try:
        with session_scope() as db:
            cfg = db.get(SimulationConfig, source_type)
            if not cfg or not cfg.enabled:
                return
            personas = ensure_persona_pool(db, settings.persona_pool_size)
            count = random.randint(cfg.batch_min, max(cfg.batch_min, cfg.batch_max))
            if count <= 0:
                return
            _GENERATORS[source_type](db, count, personas, image_probability=cfg.image_probability)
            logger.info("scheduled generation: %s produced %d record(s)", source_type, count)
    except Exception:
        logger.exception("scheduled generation failed for %s", source_type)


def _run_auto_export() -> None:
    try:
        with session_scope() as db:
            summary = run_export_batch(db, target_url=None, source_types=None, limit=2000, dry_run=False)
            logger.info("auto-export run: %s", summary)
    except Exception:
        logger.exception("auto-export job failed")


def sync_generation_job(source_type: str, enabled: bool, interval_seconds: int) -> None:
    job_id = f"gen_{source_type}"
    scheduler.remove_job(job_id) if scheduler.get_job(job_id) else None
    if enabled:
        scheduler.add_job(
            _run_generation,
            "interval",
            seconds=interval_seconds,
            args=[source_type],
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )


def sync_all_generation_jobs(db) -> None:
    for cfg in db.query(SimulationConfig).all():
        sync_generation_job(cfg.source_type, cfg.enabled, cfg.interval_seconds)


def sync_export_job(enabled: bool, interval_hours: int) -> None:
    job_id = "auto_export"
    scheduler.remove_job(job_id) if scheduler.get_job(job_id) else None
    if enabled:
        scheduler.add_job(
            _run_auto_export,
            "interval",
            hours=interval_hours,
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )


def start_scheduler() -> None:
    if not scheduler.running:
        scheduler.start()
