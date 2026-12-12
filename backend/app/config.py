"""Application settings, loaded from environment variables (and backend/.env in dev).

Nothing secret has a default value here: credentials must come from the environment.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"

    # Primary database (read/write) used by the app and migrations.
    database_url: str = Field(..., min_length=1)
    # Optional separate connection used ONLY to run user-defined feature SQL.
    # Point it at a role that has SELECT on source tables and nothing else.
    feature_database_url: str | None = None

    redis_url: str | None = None
    # Run background jobs inline instead of via Celery (dev/test convenience).
    jobs_eager: bool = True

    # --- Auth (Supabase JWT) ---
    auth_disabled: bool = False
    supabase_jwt_secret: str | None = None
    supabase_url: str | None = None  # used for JWKS (asymmetric keys) if set
    jwt_audience: str = "authenticated"

    # --- HTTP ---
    cors_origins: list[str] = ["http://localhost:3000"]

    # --- Feature SQL safety limits ---
    feature_query_timeout_ms: int = Field(default=10_000, ge=100, le=120_000)
    feature_query_max_rows: int = Field(default=200_000, ge=1)
    feature_sql_max_length: int = Field(default=4_000, ge=100)

    # --- ML artifacts ---
    artifact_dir: Path = BACKEND_DIR / "artifacts"

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.environment == "production":
            if self.auth_disabled:
                raise ValueError("AUTH_DISABLED must not be true in production")
            if not (self.supabase_jwt_secret or self.supabase_url):
                raise ValueError(
                    "Set SUPABASE_JWT_SECRET or SUPABASE_URL in production"
                )
            if any(o.strip() == "*" for o in self.cors_origins):
                raise ValueError("Wildcard CORS origin is not allowed in production")
        elif not self.auth_disabled and not (
            self.supabase_jwt_secret or self.supabase_url
        ):
            raise ValueError(
                "Auth is enabled but neither SUPABASE_JWT_SECRET nor SUPABASE_URL "
                "is set. Configure one, or set AUTH_DISABLED=true for local dev."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
