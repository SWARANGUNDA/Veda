"""Application configuration loaded from environment variables and `.env`."""

from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for VEDA backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    veda_mode: Literal["local", "hybrid"] = "local"
    llm_provider: Literal["ollama", "mock"] = "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "gemma3:4b"
    llm_timeout_seconds: float = Field(default=60.0, ge=1.0, le=300.0)

    stt_provider: Literal["bilingual", "whisper", "indic", "mock"] = "bilingual"
    whisper_model: str = "tiny"
    indic_stt_repo: str = "parismitaglobalsolutions/indicconformer-sherpa-onnx"

    tts_provider: Literal["piper", "piper_http", "mock"] = "piper"
    tts_en_voice: str = "en_US-kristin-medium"
    tts_te_voice: str = "te_IN-padmavathi-medium"
    piper_models_dir: str = "./data/models/piper"
    piper_http_url: str = ""
    wake_word_enabled: bool = False

    database_url: str = "sqlite:///./data/veda.db"
    timezone: str = "Asia/Kolkata"
    telephony_provider: str = "mock"
    whatsapp_provider: str = "mock"
    allow_paid_services: bool = False
    veda_auth_token: str = ""
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        ZoneInfo(value)
        return value

    @field_validator("ollama_url", "piper_http_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def cors_origin_list(self) -> list[str]:
        """Return exact allowlisted CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def zone_info(self) -> ZoneInfo:
        """Return the configured ZoneInfo instance."""
        return ZoneInfo(self.timezone)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
