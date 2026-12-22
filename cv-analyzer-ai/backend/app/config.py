"""Application configuration loaded from environment variables / `.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EffortLevel = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CV Analyzer AI"
    app_version: str = "1.0.0"

    # --- Anthropic / Claude -------------------------------------------------
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: EffortLevel = "medium"
    anthropic_timeout_seconds: float = Field(default=120.0, gt=0)
    anthropic_max_retries: int = Field(default=2, ge=0, le=10)
    anthropic_max_tokens: int = Field(default=16000, ge=1024)
    anthropic_enable_fallbacks: bool = True

    # --- HTTP -----------------------------------------------------------------
    frontend_url: str = "http://localhost:4200"

    # --- Limits ---------------------------------------------------------------
    max_upload_size_mb: int = Field(default=10, gt=0, le=50)
    max_cv_characters: int = Field(default=60_000, gt=0)
    max_job_description_characters: int = Field(default=20_000, gt=0)
    min_job_description_characters: int = Field(default=30, ge=1)
    analysis_timeout_seconds: float = Field(default=300.0, gt=0)

    # --- Agent result cache (avoids re-running the LLM agents for identical input) ---
    agent_cache_ttl_seconds: float = Field(default=900.0, ge=0, description="0 disables the cache.")
    agent_cache_max_entries: int = Field(default=128, ge=0)

    # --- Machine Learning Agent -------------------------------------------------
    ml_model_dir: Path = Path(__file__).parent / "ml" / "artifacts"

    log_level: str = "INFO"

    @field_validator("anthropic_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("anthropic_model", mode="before")
    @classmethod
    def _empty_model_uses_default(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return "claude-opus-5-5"
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.frontend_url.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def ai_configured(self) -> bool:
        return self.anthropic_api_key is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()
