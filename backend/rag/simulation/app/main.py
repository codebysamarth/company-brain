from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, engine, session_scope
from app.generators.personas import ensure_persona_pool
from app.models import SimulationConfig
from app.routers import bridge_api, browse, control, email_api, media, mock_ingestion, slack_api, tickets_api
from app.scheduler import start_scheduler, sync_all_generation_jobs, sync_export_job

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="RAG Ingestion Simulation Sandbox",
    description=(
        "Simulated email / Slack / ticketing corporate data sources for testing "
        "the Data Ingestion & RAG subsystem, plus output endpoints for feeding "
        "generated documents into that pipeline."
    ),
    version="1.0.0",
)

app.include_router(email_api.router)
app.include_router(slack_api.router)
app.include_router(tickets_api.router)
app.include_router(media.router)
app.include_router(control.router)
app.include_router(bridge_api.router)
app.include_router(mock_ingestion.router)
app.include_router(browse.router)

app.mount("/static", StaticFiles(directory="static"), name="static")

_DEFAULT_SOURCE_TYPES = ["email", "messaging", "ticketing"]


@app.on_event("startup")
def on_startup() -> None:
    Base.metadata.create_all(bind=engine)

    with session_scope() as db:
        for st in _DEFAULT_SOURCE_TYPES:
            if not db.get(SimulationConfig, st):
                db.add(
                    SimulationConfig(
                        source_type=st,
                        enabled=settings.scheduler_enabled_on_boot,
                        interval_seconds=settings.default_interval_seconds,
                        batch_min=settings.default_batch_min,
                        batch_max=settings.default_batch_max,
                        image_probability=settings.default_image_probability,
                        failure_rate=settings.default_failure_rate,
                    )
                )
        db.flush()
        ensure_persona_pool(db, settings.persona_pool_size)

    start_scheduler()
    with session_scope() as db:
        sync_all_generation_jobs(db)
    sync_export_job(settings.auto_export_enabled_on_boot, settings.auto_export_interval_hours)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def dashboard():
    return FileResponse("static/dashboard.html")
