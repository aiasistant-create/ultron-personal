"""AMBROSE Configuration & Settings Management.

Loads configuration from environment variables (.env) with strict validation.
Ensures cloud credentials are kept exclusively on the backend.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings with secure defaults."""

    model_config = SettingsConfigDict(
        env_file=None if os.environ.get("ENVIRONMENT") == "test" else BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core Identity
    APP_NAME: str = "AMBROSE"
    APP_VERSION: str = "0.1.0"
    TAGLINE: str = "Your Personal Intelligence."
    OWNER_TITLE: str = "Sir"
    ENVIRONMENT: Literal["development", "production", "test"] = "development"

    # Network Binding (Strict 127.0.0.1 as required by security policy)
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Personal Cloud Access Guard (empty = disabled for local dev/tests)
    APP_ACCESS_KEY: str = ""

    # Model Routing & Privacy Policy
    DEFAULT_PROVIDER: Literal["ollama", "openai", "gemini"] = "ollama"
    ALLOW_CLOUD_FALLBACK: bool = False  # Cloud fallback must be disabled by default
    REQUIRE_APPROVAL_FOR_RISKY_OPS: bool = True
    MAX_HISTORY_MESSAGES: int = 40

    # Local AI - Ollama Configuration
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    # Default recommended model for RTX 4050 6GB VRAM (3B-7B Q4)
    OLLAMA_MODEL: str = "llama3.2:3b"
    OLLAMA_TIMEOUT_SECONDS: float = 60.0

    # Cloud AI - OpenAI / Free OpenAI-Compatible Providers (Groq, OpenRouter, GitHub Models, LLM7)
    OPENAI_API_KEY: str | None = None
    OPENAI_BASE_URL: str | None = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_ENABLED: bool = False
    OPENAI_TIMEOUT_SECONDS: float = 45.0

    # Cloud AI - Google Gemini Configuration (Backend Only)
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_ENABLED: bool = False
    GEMINI_TIMEOUT_SECONDS: float = 45.0

    # Voice - ElevenLabs TTS Proxy (Backend Only)
    ELEVENLABS_ENABLED: bool = False
    ELEVENLABS_API_KEY: str | None = None
    ELEVENLABS_VOICE_ID: str | None = None
    ELEVENLABS_MODEL_ID: str = "eleven_flash_v2_5"
    ELEVENLABS_TIMEOUT_SECONDS: float = 30.0

    # Optional Third-Party Video Generation API Key (Pollinations)
    POLLINATIONS_API_KEY: str | None = None

    # Optional Gmail / SMTP Email Sending (Requires explicit UI click confirmation)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 465
    SMTP_USER: str | None = None
    SMTP_APP_PASSWORD: str | None = None

    # Google OAuth (YouTube + Calendar - Backend Only, Optional)
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None

    # Easy-Mode Read-Only Tool Integrations (No OAuth required)
    YOUTUBE_API_KEY: str | None = None
    YOUTUBE_CHANNEL_ID: str | None = None
    GOOGLE_CALENDAR_ICAL_URL: str | None = None

    # Storage (SQLite local fallback OR Cloud Postgres DATABASE_URL for Option B)
    DATABASE_PATH: str = "ambrose.db"
    DATABASE_URL: str | None = None

    # Optional deployed frontend origin (e.g. https://ultron-personal.vercel.app)
    FRONTEND_URL: str | None = None

    # CORS Allowed Origins
    CORS_ORIGINS: list[str] = Field(
        default=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "tauri://localhost",
            "http://tauri.localhost",
        ]
    )

    @property
    def effective_cors_origins(self) -> list[str]:
        """Return CORS origins merged with optional FRONTEND_URL."""
        origins = list(self.CORS_ORIGINS)
        if self.FRONTEND_URL and self.FRONTEND_URL.strip():
            clean = self.FRONTEND_URL.strip().rstrip("/")
            if clean not in origins:
                origins.append(clean)
        return origins

    @property
    def db_file_path(self) -> Path:
        """Return resolved database file path anchored to PROJECT_ROOT."""
        raw = self.DATABASE_PATH.strip()
        if raw == ":memory:" or raw.startswith("file:") or raw.startswith("sqlite:"):
            return Path(raw)
        path_obj = Path(raw)
        if path_obj.is_absolute():
            return path_obj.resolve()
        return (PROJECT_ROOT / path_obj).resolve()


@lru_cache
def get_settings() -> Settings:
    """Singleton getter for application settings."""
    return Settings()
