"""Database Session & Schema Initialization (Local SQLite + Cloud Postgres)."""

import logging
from pathlib import Path
from typing import Any

import aiosqlite

from app.core.config import get_settings

logger = logging.getLogger("ambrose.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    sender TEXT NOT NULL, -- 'user', 'assistant', 'system'
    content TEXT NOT NULL,
    provider_used TEXT,
    model_used TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    details TEXT NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_memories (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

POSTGRES_SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS conversations (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS messages (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        sender TEXT NOT NULL,
        content TEXT NOT NULL,
        provider_used TEXT,
        model_used TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id);",
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        id SERIAL PRIMARY KEY,
        event_type TEXT NOT NULL,
        details TEXT NOT NULL,
        timestamp TIMESTAMPTZ DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS user_memories (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS user_tasks (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        done BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """,
]

_pg_pool: Any = None


def is_postgres_enabled() -> bool:
    """Return True when DATABASE_URL points to a PostgreSQL instance."""
    url = (get_settings().DATABASE_URL or "").strip().lower()
    return url.startswith("postgresql://") or url.startswith("postgres://")


async def get_pg_pool() -> Any:
    """Return (or lazily create) the asyncpg connection pool for Cloud Postgres."""
    global _pg_pool
    if _pg_pool is not None:
        return _pg_pool

    import asyncpg  # Lazy import so local SQLite dev requires no extra binary

    raw_url = (get_settings().DATABASE_URL or "").strip()
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql://" + raw_url[len("postgres://") :]
    _pg_pool = await asyncpg.create_pool(dsn=raw_url, min_size=1, max_size=5)
    return _pg_pool


async def close_db() -> None:
    """Gracefully close cloud database pool on shutdown."""
    global _pg_pool
    if _pg_pool is not None:
        await _pg_pool.close()
        _pg_pool = None


def _get_connection_target(db_path: Path, raw_setting: str) -> tuple[str | Path, bool]:
    """Determine the connect target and whether URI mode must be enabled."""
    raw = raw_setting.strip()
    if raw.startswith("file:"):
        return raw, True
    return db_path, False


async def init_db() -> None:
    """Initialize database schema (Postgres if DATABASE_URL set, else SQLite)."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            for stmt in POSTGRES_SCHEMA_STATEMENTS:
                await conn.execute(stmt)
        logger.info("PostgreSQL database initialized via DATABASE_URL.")
        return

    settings = get_settings()
    db_path = settings.db_file_path
    target, is_uri = _get_connection_target(db_path, settings.DATABASE_PATH)

    if not is_uri and str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(target, uri=is_uri) as db:
        await db.executescript(SCHEMA_SQL)
        await db.commit()
    logger.info("SQLite database initialized at: %s (uri=%s)", target, is_uri)


async def get_db_connection() -> aiosqlite.Connection:
    """Acquire an async SQLite database connection."""
    settings = get_settings()
    db_path = settings.db_file_path
    target, is_uri = _get_connection_target(db_path, settings.DATABASE_PATH)
    conn = await aiosqlite.connect(target, uri=is_uri)
    conn.row_factory = aiosqlite.Row
    return conn
