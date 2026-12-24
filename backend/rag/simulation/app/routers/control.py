"""
Simulation control plane — everything the dashboard's per-source cards
call. Requires X-API-Key (this is the "money" plane, distinct from the
open, read-only /sources/* connector APIs).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.generators.email_gen import generate_emails
from app.generators.personas import ensure_persona_pool
from app.generators.slack_gen import generate_slack_messages
from app.generators.ticket_gen import generate_tickets
from app.models import (
    ChaosEventLog,
    EmailMessage,
    ExportLog,
    Persona,
    SimulationConfig,
    SlackMessage,
    Ticket,
)
from app.schemas import GenerateRequest, SourceConfigUpdate
from app.scheduler import sync_all_generation_jobs, sync_export_job, sync_generation_job
from app.security import require_api_key

router = APIRouter(prefix="/control", tags=["control"], dependencies=[Depends(require_api_key)])

_GENERATORS = {
    "email": generate_emails,
    "messaging": generate_slack_messages,
    "ticketing": generate_tickets,
}

_MODELS = {"email": EmailMessage, "messaging": SlackMessage, "ticketing": Ticket}


def _cfg_dict(cfg: SimulationConfig) -> dict:
    return {
        "source_type": cfg.source_type,
        "enabled": cfg.enabled,
        "interval_seconds": cfg.interval_seconds,
        "batch_min": cfg.batch_min,
        "batch_max": cfg.batch_max,
        "image_probability": cfg.image_probability,
        "failure_rate": cfg.failure_rate,
    }


@router.get("/status")
def status(db: Session = Depends(get_db)):
    configs = {c.source_type: _cfg_dict(c) for c in db.query(SimulationConfig).all()}
    counts = {
        st: {
            "total": db.query(model).count(),
            "pending_export": db.query(model).filter(model.exported.is_(False)).count(),
        }
        for st, model in _MODELS.items()
    }
    return {
        "sources": {
            st: {**configs.get(st, {}), **counts.get(st, {})}
            for st in _MODELS
        },
        "persona_count": db.query(Persona).count(),
        "recent_chaos_events": db.query(ChaosEventLog).order_by(ChaosEventLog.triggered_at.desc()).limit(10).count(),
        "recent_exports": db.query(ExportLog).order_by(ExportLog.attempted_at.desc()).limit(10).count(),
    }


@router.post("/{source_type}/generate")
def generate_now(source_type: str, req: GenerateRequest, db: Session = Depends(get_db)):
    if source_type not in _GENERATORS:
        raise HTTPException(status_code=404, detail="unknown source_type")
    cfg = db.get(SimulationConfig, source_type)
    image_probability = req.include_images if req.include_images is not None else (cfg.image_probability if cfg else 0.25)
    if req.include_images is True:
        image_probability = 1.0
    elif req.include_images is False:
        image_probability = 0.0

    personas = ensure_persona_pool(db, settings.persona_pool_size)
    created = _GENERATORS[source_type](db, req.count, personas, image_probability=image_probability)
    return {"source_type": source_type, "created": len(created), "ids": [getattr(r, "id", None) for r in created]}


@router.get("/{source_type}/config")
def get_config(source_type: str, db: Session = Depends(get_db)):
    cfg = db.get(SimulationConfig, source_type)
    if not cfg:
        raise HTTPException(status_code=404, detail="unknown source_type")
    return _cfg_dict(cfg)


@router.patch("/{source_type}/config")
def update_config(source_type: str, update: SourceConfigUpdate, db: Session = Depends(get_db)):
    cfg = db.get(SimulationConfig, source_type)
    if not cfg:
        raise HTTPException(status_code=404, detail="unknown source_type")

    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(cfg, field, value)
    db.commit()
    db.refresh(cfg)

    sync_generation_job(cfg.source_type, cfg.enabled, cfg.interval_seconds)
    return _cfg_dict(cfg)


@router.post("/scheduler/sync")
def resync_scheduler(db: Session = Depends(get_db)):
    """Re-applies every source's config to the live scheduler. Useful after
    a fresh boot or if jobs somehow drifted from `simulation_config`."""
    sync_all_generation_jobs(db)
    return {"status": "synced"}


@router.post("/auto-export/config")
def update_auto_export(enabled: bool, interval_hours: int = 24):
    sync_export_job(enabled, interval_hours)
    return {"enabled": enabled, "interval_hours": interval_hours}


@router.post("/reset")
def reset_all(keep_personas: bool = True, db: Session = Depends(get_db)):
    """Wipes generated data for a clean re-run. Personas are kept by
    default since regenerating them changes every author identity, which
    makes before/after comparisons harder."""
    for model in _MODELS.values():
        db.query(model).delete()
    db.query(ExportLog).delete()
    db.query(ChaosEventLog).delete()
    if not keep_personas:
        db.query(Persona).delete()
    db.commit()
    return {"status": "reset", "keep_personas": keep_personas}


@router.get("/chaos-log")
def chaos_log(limit: int = 50, db: Session = Depends(get_db)):
    events = db.query(ChaosEventLog).order_by(ChaosEventLog.triggered_at.desc()).limit(limit).all()
    return [
        {
            "source_type": e.source_type,
            "endpoint": e.endpoint,
            "event_type": e.event_type,
            "triggered_at": e.triggered_at.isoformat(),
        }
        for e in events
    ]
