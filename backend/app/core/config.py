import os
import secrets
from typing import List, Literal, Optional
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_JWT_PLACEHOLDERS = {
    "",
    "company-brain-insecure-secret-key-for-dev-change-in-prod",
    "secret",
    "changeme",
    "dev-secret",
}


class Settings(BaseSettings):
    PROJECT_NAME: str = "Company Brain - Full-Stack Interface & Governance Auth Service"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"

    # Security / JWT
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=15)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=7)
    COOKIE_SECURE: Optional[bool] = None
    AUTH_RATE_LIMIT_ENABLED: bool = True
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=20, ge=1)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1)

    # Database
    DATABASE_URL: str = "sqlite:///./company_brain.db"

    # Development / Mock safeguards (strictly forbidden in production)
    SEED_DEMO_USERS: Optional[bool] = None
    ENABLE_MOCK_ENDPOINTS: Optional[bool] = None
    DEV_ADMIN_PASSWORD: str = ""
    DEV_OPERATOR_PASSWORD: str = ""
    DEV_VIEWER_PASSWORD: str = ""

    # Team 1a Search API Integration (loaded from environment; never hardcoded)
    SEARCH_API_URL: str = ""
    TEAM_A_API_KEY: str = ""

    # Team 1b Execution & Monitoring Integration (loaded from environment; never hardcoded)
    TEAM_B_URL: str = ""
    TEAM_B_API_KEY: str = ""
    USE_LIVE_TEAM_B: bool = False

    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=(".env", "../.env", "backend/.env"),
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_environment_configuration(self) -> "Settings":
        """Validate secrets, external URLs, and dev-only flags based on ENVIRONMENT."""
        trimmed_secret = (self.JWT_SECRET_KEY or "").strip()

        if self.ENVIRONMENT == "production":
            if not trimmed_secret or trimmed_secret in _INSECURE_JWT_PLACEHOLDERS or len(trimmed_secret) < 32:
                raise ValueError(
                    "Invalid production configuration: JWT_SECRET_KEY must be explicitly set "
                    "to a secure random value of at least 32 characters."
                )
            if self.SEED_DEMO_USERS is True:
                raise ValueError(
                    "Invalid production configuration: SEED_DEMO_USERS cannot be enabled in production."
                )
            if self.ENABLE_MOCK_ENDPOINTS is True:
                raise ValueError(
                    "Invalid production configuration: ENABLE_MOCK_ENDPOINTS cannot be enabled in production."
                )
            if not self.DATABASE_URL or self.DATABASE_URL.startswith("sqlite"):
                raise ValueError(
                    "Invalid production configuration: DATABASE_URL must configure a non-SQLite "
                    "production database (e.g., PostgreSQL)."
                )
            if not (self.SEARCH_API_URL or "").strip() or not (self.TEAM_A_API_KEY or "").strip():
                raise ValueError(
                    "Invalid production configuration: SEARCH_API_URL and TEAM_A_API_KEY are required."
                )
            if self.USE_LIVE_TEAM_B and (
                not (self.TEAM_B_URL or "").strip() or not (self.TEAM_B_API_KEY or "").strip()
            ):
                raise ValueError(
                    "Invalid production configuration: TEAM_B_URL and TEAM_B_API_KEY are required "
                    "when USE_LIVE_TEAM_B is enabled."
                )
            if "*" in self.BACKEND_CORS_ORIGINS:
                raise ValueError(
                    "Invalid production configuration: wildcard '*' in BACKEND_CORS_ORIGINS "
                    "is not permitted with credentialed requests."
                )

            self.SEED_DEMO_USERS = False
            self.ENABLE_MOCK_ENDPOINTS = False
            if self.COOKIE_SECURE is None:
                self.COOKIE_SECURE = True
        else:
            if not trimmed_secret or trimmed_secret in _INSECURE_JWT_PLACEHOLDERS:
                # Ephemeral secret for local dev/test when no key is configured in .env
                self.JWT_SECRET_KEY = secrets.token_urlsafe(32)
            if self.SEED_DEMO_USERS is None:
                self.SEED_DEMO_USERS = True
            if self.ENABLE_MOCK_ENDPOINTS is None:
                self.ENABLE_MOCK_ENDPOINTS = True
            if self.COOKIE_SECURE is None:
                self.COOKIE_SECURE = False

        # Normalize potentially blank or whitespace-only API keys
        self.TEAM_A_API_KEY = (self.TEAM_A_API_KEY or "").strip()
        self.TEAM_B_API_KEY = (self.TEAM_B_API_KEY or "").strip()
        self.SEARCH_API_URL = (self.SEARCH_API_URL or "").strip()
        self.TEAM_B_URL = (self.TEAM_B_URL or "").strip()
        return self


settings = Settings()
