"""Pytest configuration and test fixtures for AMBROSE."""

import os
from pathlib import Path

import pytest_asyncio

# Force test environment variables before importing app
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_PATH"] = ":memory:"
os.environ["DEFAULT_PROVIDER"] = "ollama"
os.environ["ALLOW_CLOUD_FALLBACK"] = "false"
os.environ["OPENAI_ENABLED"] = "false"
os.environ["GEMINI_ENABLED"] = "false"
os.environ["ELEVENLABS_ENABLED"] = "false"
os.environ["APP_ACCESS_KEY"] = ""

from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.db.session import init_db
from app.main import create_app


@pytest_asyncio.fixture(autouse=True)
async def setup_test_db(tmp_path: Path):
    """Provide an isolated database per test."""
    test_db = str(tmp_path / "test_ambrose.db")
    settings = get_settings()
    settings.DATABASE_PATH = test_db
    await init_db()
    yield
    if Path(test_db).exists():
        try:
            Path(test_db).unlink()
        except Exception:
            pass


@pytest_asyncio.fixture
async def async_client():
    """Async HTTP test client for FastAPI."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
