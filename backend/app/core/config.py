"""Application configuration loaded from environment variables with safe defaults."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for CareConnect backend services."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CareConnect"
    app_version: str = "0.1.0"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_debug: bool = True
    api_v1_prefix: str = "/api/v1"

    # Security & tokens
    secret_key: str = Field(
        default="careconnect-local-dev-secret-change-in-production-64chars-min",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    mfa_issuer_name: str = "CareConnect"
    break_glass_duration_minutes: int = 60

    # Database
    database_url: str = "sqlite:///./careconnect_dev.db"
    test_database_url: str = "sqlite:///./careconnect_test.db"
    db_echo: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Cache & background coordination
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_per_minute: int = 120

    # Storage
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: Path = Path("./local_storage")

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Interoperability & external integration adapters
    fhir_base_url: str = "http://localhost:8000/api/v1/fhir"
    abdm_mode: Literal["sandbox", "disabled"] = "sandbox"
    notification_adapter: Literal["mock", "smtp", "webhook"] = "mock"
    telemedicine_adapter: Literal["local_demo", "webrtc_gateway"] = "local_demo"
    payment_adapter: Literal["sandbox", "stripe", "razorpay"] = "sandbox"

    @field_validator("cors_origins")
    @classmethod
    def _normalize_cors(cls, value: str) -> str:
        return ",".join(origin.strip() for origin in value.split(",") if origin.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_database_url(self) -> str:
        if self.app_env == "test":
            return self.test_database_url
        return self.database_url

    @property
    def is_sqlite(self) -> bool:
        return self.effective_database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
