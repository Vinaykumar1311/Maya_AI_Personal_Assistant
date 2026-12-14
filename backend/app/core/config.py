"""Application settings.

Values come from environment variables and an optional ``.env`` file.
Environment variables win over the file, so a test or a shell session can
override any value without editing the file. Secrets are never logged.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime configuration for the whole application."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # LLM
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_temperature: float = 0.3
    gemini_timeout_seconds: float = 120.0

    # Optional fallback provider (OpenAI-compatible)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # External tools
    weather_api_key: str = ""
    weather_base_url: str = "https://api.openweathermap.org/data/2.5/weather"
    tavily_api_key: str = ""
    tavily_url: str = "https://api.tavily.com/search"
    http_timeout_seconds: float = 20.0

    # Google (Gmail and Calendar OAuth)
    google_credentials_file: Path = Path("./credentials.json")
    google_redirect_uri: str = "http://127.0.0.1:8000/api/google/oauth/callback"
    google_timezone: str = "UTC"
    google_token_dir: Path | None = None

    # Server
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins_raw: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias="MAYA_CORS_ORIGINS",
    )

    # Storage
    data_dir: Path = Field(default=Path("./data"), validation_alias="MAYA_DATA_DIR")

    # Document AI
    embedding_model: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        validation_alias="MAYA_EMBEDDING_MODEL",
    )
    chunk_size: int = Field(default=1000, validation_alias="MAYA_CHUNK_SIZE")
    chunk_overlap: int = Field(default=150, validation_alias="MAYA_CHUNK_OVERLAP")
    retrieval_k: int = Field(default=4, validation_alias="MAYA_RETRIEVAL_K")

    # Chat behaviour
    history_messages: int = 10
    max_message_chars: int = 8000

    @property
    def cors_origins(self) -> list[str]:
        origins = [item.strip() for item in self.cors_origins_raw.split(",") if item.strip()]
        return origins or ["http://localhost:5173"]

    @property
    def resolved_data_dir(self) -> Path:
        path = self.data_dir
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def uploads_dir(self) -> Path:
        return self.resolved_data_dir / "uploads"

    @property
    def chroma_dir(self) -> Path:
        return self.resolved_data_dir / "chroma"

    @property
    def database_path(self) -> Path:
        return self.resolved_data_dir / "maya.db"

    @property
    def resolved_google_credentials_file(self) -> Path:
        path = self.google_credentials_file
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def google_tokens_dir(self) -> Path:
        """Tokens live in local data by default, never in source control."""
        if self.google_token_dir is not None:
            path = self.google_token_dir
            return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()
        return self.resolved_data_dir / "google"

    @property
    def workspace_dir(self) -> Path:
        return self.resolved_data_dir / "workspace"

    def ensure_directories(self) -> None:
        for path in (
            self.resolved_data_dir,
            self.uploads_dir,
            self.chroma_dir,
            self.workspace_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def provider_status(self) -> dict[str, bool]:
        """Which integrations are configured. Never returns key values."""
        return {
            "gemini": bool(self.gemini_api_key),
            "groq": bool(self.groq_api_key),
            "weather": bool(self.weather_api_key),
            "tavily": bool(self.tavily_api_key),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings


def reset_settings_cache() -> None:
    """Used by tests after changing environment variables."""
    get_settings.cache_clear()
