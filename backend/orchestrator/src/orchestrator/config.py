"""Centralized configuration loaded from environment / .env (Phase 1).

Also holds the fixed constants from the specification so every subsystem
reads them from one place (agent timeout, loop cap, token ceiling, retention).
"""
from __future__ import annotations

from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- connections ---
    database_url: str = (
        "postgresql+asyncpg://orchestrator:orchestrator@localhost:5432/orchestrator"
    )
    redis_url: str = "redis://localhost:6379/0"
    search_api_url: str = "http://localhost:9001"
    # The Search tool calls Team 1a when SEARCH_API_MOCK=false (URL ending /api/v1, key in
    # X-API-Key); otherwise a local stand-in of their contract answers, e.g. for tests.
    search_api_mock: bool = True
    search_api_key: str = ""
    search_api_path: str = "/search"            # endpoint path under SEARCH_API_URL
    # Header carrying the key: "Authorization" sends "Bearer <key>"; any other name
    # (e.g. X-API-Key) sends the key as it is.
    search_api_auth_header: str = "Authorization"
    # Results per query ("top_k" in Team 1a's contract); unset = their default (10).
    search_top_k: int | None = None
    # Per request. The design says 30 s, but four attempts of 30 s plus the 1+2+4 s
    # backoff (127 s) would outlast the 120 s agent limit; 4 x 25 + 7 = 107 s fits.
    search_timeout_seconds: float = 25.0

    # --- auth (Phase 9) ---
    jwt_secret: str = "change-me-in-production"
    # NoDecode: keep the source from JSON-parsing the env value; the validator below
    # splits the comma-separated string instead.
    api_keys: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["dev-key-1"])

    # --- exposure (Cloudflare Tunnel integration) ---
    # Browser origins allowed to call the API (e.g. Team 1c's frontend); empty = no CORS.
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Interactive docs (/docs, /redoc, /openapi.json) are unauthenticated, so they are
    # off unless asked for (API_DOCS_ENABLED=true for local development).
    api_docs_enabled: bool = False

    log_level: str = "INFO"

    # --- fixed spec constants (do not change without updating the spec) ---
    agent_task_timeout_seconds: int = 120       # Req 1.5
    agent_loop_max_iterations: int = 10         # Req 5.1
    workflow_max_loops: int = 2                 # agreed: each loop-back at most twice
    workflow_max_steps: int = 25                # runbook Phase 7: backstop step ceiling
    context_max_tokens: int = 128_000           # Req 4.3
    context_retention_days: int = 30            # Req 4.4
    search_max_retries: int = 3                 # Req 6.3
    bottleneck_consecutive_threshold: int = 3   # Req 10.5
    bottleneck_timeout_increase_factor: float = 1.5  # Req 10.5
    bottleneck_min_samples: int = 20            # runbook Phase 11: no p95 from too few runs

    @field_validator("api_keys", "cors_allow_origins", mode="before")
    @classmethod
    def _split_api_keys(cls, v: object) -> object:
        """Accept a comma-separated string from the environment."""
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @property
    def asyncpg_dsn(self) -> str:
        """database_url with the SQLAlchemy driver prefix stripped, for raw asyncpg."""
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://")


# Values published in .env.example and the docs: anyone can guess them.
_EXAMPLE_SECRETS = {"dev-key-1", "dev-key-2", "change-me-in-production"}
MIN_API_KEY_LENGTH = 16
MIN_JWT_SECRET_LENGTH = 32


def secret_warnings(config: Settings) -> list[str]:
    """Why the configured credentials are unsafe to expose publicly (empty when fine)."""
    warnings = [
        f"API key #{index} is a published example value"
        if key in _EXAMPLE_SECRETS
        else f"API key #{index} is shorter than {MIN_API_KEY_LENGTH} characters"
        for index, key in enumerate(config.api_keys, start=1)
        if key in _EXAMPLE_SECRETS or len(key) < MIN_API_KEY_LENGTH
    ]
    if config.jwt_secret in _EXAMPLE_SECRETS:
        warnings.append("JWT_SECRET is the published example value")
    elif len(config.jwt_secret) < MIN_JWT_SECRET_LENGTH:
        warnings.append(f"JWT_SECRET is shorter than {MIN_JWT_SECRET_LENGTH} characters")
    return warnings


def get_settings() -> Settings:
    return Settings()


settings = get_settings()
