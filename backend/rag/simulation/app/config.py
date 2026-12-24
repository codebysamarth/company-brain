"""
Central configuration for the simulation sandbox.

Everything is overridable via environment variables (see .env.example) so the
same image works unmodified in docker-compose, CI, or a bare local run.
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SIM_", extra="ignore")

    # --- Database -----------------------------------------------------
    # ponytail: default to local sqlite database for frictionless local development; overridable via SIM_DATABASE_URL (e.g. in docker-compose)
    database_url: str = "sqlite:///simulation.db"

    # --- App / security -------------------------------------------------
    api_key: str = "sandbox-local-key"  # sent as X-API-Key, mirrors the real Ingestion_Service contract
    media_root: str = "static/media"
    public_base_url: str = "http://localhost:8000"  # used to build absolute media/source URLs

    # --- Downstream ingestion pipeline (Team 1a) ------------------------
    # Where /bridge/export-batch pushes DocumentSubmissionRequest payloads.
    # Defaults to this sandbox's own mock receiver so the whole loop is
    # demonstrable with zero external dependencies.
    ingestion_target_url: str = "http://localhost:8000/mock-ingestion/api/v1/documents"
    ingestion_api_key: str = "sandbox-local-key"

    # --- Scheduler defaults ---------------------------------------------
    scheduler_enabled_on_boot: bool = False
    default_interval_seconds: int = 300  # 5 min trickle per source
    default_batch_min: int = 1
    default_batch_max: int = 4
    default_image_probability: float = 0.25
    default_failure_rate: float = 0.0

    # 24h auto-export cron (the behaviour the user described: "every 24
    # hours the ingestion pipeline drains the simulated store"). Disabled by
    # default so nothing fires unexpectedly in a fresh sandbox.
    auto_export_enabled_on_boot: bool = False
    auto_export_interval_hours: int = 24

    persona_pool_size: int = 18


settings = Settings()
