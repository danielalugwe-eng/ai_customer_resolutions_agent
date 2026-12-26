import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    app_secret: SecretStr = Field(min_length=32)
    environment: Literal["local", "test", "production"] = "production"
    cookie_secure: bool = True
    allowed_origins: list[str] = ["http://localhost:5173"]
    simulation_mode: Literal["manual", "automatic"] = "manual"
    session_hours: int = Field(default=24, ge=1, le=24)
    support_model_mode: Literal["deterministic", "ollama", "openai"] = "deterministic"
    ollama_model: str = ""
    ollama_model_allowlist: list[str] = []
    ollama_context_tokens: int = Field(default=2048, ge=1024, le=4096)
    # 0 frees the memory after each question, but then every question waits for the model to load.
    ollama_keep_alive_seconds: int = Field(default=300, ge=0, le=3600)
    ollama_retries: int = Field(default=0, ge=0, le=1)
    model_max_input_chars: int = Field(default=4096, ge=128, le=8192)
    model_max_output_tokens: int = Field(default=128, ge=32, le=512)
    # On the owner's computer qwen3.5:4b answers in 13 to 19 seconds, or 49 and more from a slow disk.
    model_timeout_seconds: float = Field(default=60, ge=1, le=60)
    model_max_concurrency: int = Field(default=1, ge=1, le=4)
    # Shoppers who may wait for the model. Each one keeps a worker thread busy meanwhile.
    model_queue_size: int = Field(default=2, ge=0, le=8)
    openai_model: str = ""
    openai_model_allowlist: list[str] = []
    openai_api_key: SecretStr | None = None
    # Only 0 until the owner approves a budget. A settings file holds text, so this is a number range.
    openai_spend_limit_usd: int = Field(default=0, ge=0, le=0)
    support_inspector: bool = False

    @model_validator(mode="after")
    def validate_security(self) -> "Settings":
        if not self.database_url.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("PostgreSQL with psycopg is required")
        if self.environment == "production" and not self.cookie_secure:
            raise ValueError("Production requires Secure session cookies")
        if self.environment == "production" and any(
            not origin.startswith("https://") for origin in self.allowed_origins
        ):
            raise ValueError("Production requires HTTPS origins")
        if self.support_inspector and self.environment == "production":
            raise ValueError("The support inspector is limited to local and test environments")
        if not self.allowed_origins or "*" in self.allowed_origins:
            raise ValueError("Explicit trusted origins are required")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=os.environ.get("M1_ENV_FILE", ROOT / "backend/.env"))  # type: ignore[call-arg]
