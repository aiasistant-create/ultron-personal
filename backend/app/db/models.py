"""Database Data Access Object (DAO) helpers for conversations, messages, memory, and tasks.

Supports both local SQLite (aiosqlite) and Cloud PostgreSQL (asyncpg via DATABASE_URL).
"""

import uuid
from typing import Any

from app.db.session import get_db_connection, get_pg_pool, is_postgres_enabled


def _normalize_row(row: Any) -> dict[str, Any]:
    """Convert SQLite/asyncpg row record into JSON-serializable dict."""
    data = dict(row)
    for ts_field in ("created_at", "updated_at"):
        val = data.get(ts_field)
        if val is not None and not isinstance(val, str):
            data[ts_field] = val.isoformat()
    return data


async def create_conversation(title: str = "New Conversation", conversation_id: str | None = None) -> str:
    """Create a new conversation record."""
    cid = conversation_id or str(uuid.uuid4())
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO conversations (id, title) VALUES ($1, $2) ON CONFLICT (id) DO NOTHING",
                cid,
                title,
            )
        return cid

    conn = await get_db_connection()
    try:
        await conn.execute(
            "INSERT INTO conversations (id, title) VALUES (?, ?)",
            (cid, title),
        )
        await conn.commit()
        return cid
    finally:
        await conn.close()


async def get_conversation(conversation_id: str) -> dict[str, Any] | None:
    """Retrieve conversation metadata."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, title, created_at, updated_at FROM conversations WHERE id = $1",
                conversation_id,
            )
        return _normalize_row(row) if row else None

    conn = await get_db_connection()
    try:
        cursor = await conn.execute(
            "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
            (conversation_id,),
        )
        row = await cursor.fetchone()
        return _normalize_row(row) if row else None
    finally:
        await conn.close()


async def list_conversations(limit: int = 50) -> list[dict[str, Any]]:
    """List recent conversations."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC LIMIT $1",
                limit,
            )
        return [_normalize_row(row) for row in rows]

    conn = await get_db_connection()
    try:
        cursor = await conn.execute(
            "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [_normalize_row(row) for row in rows]
    finally:
        await conn.close()


async def save_message(
    conversation_id: str,
    sender: str,
    content: str,
    provider_used: str | None = None,
    model_used: str | None = None,
) -> str:
    """Persist a message and update conversation timestamp."""
    mid = str(uuid.uuid4())
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO conversations (id, title) VALUES ($1, $2) ON CONFLICT (id) DO NOTHING",
                    conversation_id,
                    "Conversation",
                )
                await conn.execute(
                    """
                    INSERT INTO messages (id, conversation_id, sender, content, provider_used, model_used)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    """,
                    mid,
                    conversation_id,
                    sender,
                    content,
                    provider_used,
                    model_used,
                )
                await conn.execute(
                    "UPDATE conversations SET updated_at = NOW() WHERE id = $1",
                    conversation_id,
                )
        return mid

    conn = await get_db_connection()
    try:
        await conn.execute(
            "INSERT OR IGNORE INTO conversations (id, title) VALUES (?, ?)",
            (conversation_id, "Conversation"),
        )
        await conn.execute(
            """
            INSERT INTO messages (id, conversation_id, sender, content, provider_used, model_used)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (mid, conversation_id, sender, content, provider_used, model_used),
        )
        await conn.execute(
            "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (conversation_id,),
        )
        await conn.commit()
        return mid
    finally:
        await conn.close()


async def get_conversation_messages(conversation_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Fetch chronological messages for a conversation."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, conversation_id, sender, content, provider_used, model_used, created_at
                FROM messages
                WHERE conversation_id = $1
                ORDER BY created_at ASC
                LIMIT $2
                """,
                conversation_id,
                limit,
            )
        return [_normalize_row(row) for row in rows]

    conn = await get_db_connection()
    try:
        cursor = await conn.execute(
            """
            SELECT id, conversation_id, sender, content, provider_used, model_used, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (conversation_id, limit),
        )
        rows = await cursor.fetchall()
        return [_normalize_row(row) for row in rows]
    finally:
        await conn.close()


async def delete_conversation(conversation_id: str) -> bool:
    """Delete a conversation and its messages."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            res = await conn.execute(
                "DELETE FROM conversations WHERE id = $1",
                conversation_id,
            )
        return res.endswith("1")

    conn = await get_db_connection()
    try:
        cursor = await conn.execute(
            "DELETE FROM conversations WHERE id = ?",
            (conversation_id,),
        )
        await conn.commit()
        return cursor.rowcount > 0
    finally:
        await conn.close()


async def list_memories() -> list[dict[str, Any]]:
    """List saved long-term memory facts ordered by key."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT key, value, updated_at FROM user_memories ORDER BY key ASC"
            )
        return [_normalize_row(row) for row in rows]

    conn = await get_db_connection()
    try:
        cursor = await conn.execute(
            "SELECT key, value, updated_at FROM user_memories ORDER BY key ASC"
        )
        rows = await cursor.fetchall()
        return [_normalize_row(row) for row in rows]
    finally:
        await conn.close()


async def upsert_memory(key: str, value: str) -> dict[str, Any]:
    """Create or update a personal long-term memory fact."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO user_memories (key, value, updated_at)
                VALUES ($1, $2, NOW())
                ON CONFLICT(key) DO UPDATE SET
                    value = EXCLUDED.value,
                    updated_at = NOW()
                """,
                key,
                value,
            )
            row = await conn.fetchrow(
                "SELECT key, value, updated_at FROM user_memories WHERE key = $1",
                key,
            )
        return _normalize_row(row) if row else {"key": key, "value": value}

    conn = await get_db_connection()
    try:
        await conn.execute(
            """
            INSERT INTO user_memories (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, value),
        )
        await conn.commit()
        cursor = await conn.execute(
            "SELECT key, value, updated_at FROM user_memories WHERE key = ?",
            (key,),
        )
        row = await cursor.fetchone()
        return _normalize_row(row) if row else {"key": key, "value": value}
    finally:
        await conn.close()


async def delete_memory(key: str) -> bool:
    """Delete a saved long-term memory fact."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            res = await conn.execute("DELETE FROM user_memories WHERE key = $1", key)
        return res.endswith("1")

    conn = await get_db_connection()
    try:
        cursor = await conn.execute("DELETE FROM user_memories WHERE key = ?", (key,))
        await conn.commit()
        return cursor.rowcount > 0
    finally:
        await conn.close()


async def list_tasks(include_done: bool = True) -> list[dict[str, Any]]:
    """List saved personal tasks ordered by completion then creation time."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        query = (
            "SELECT id, title, done, created_at FROM user_tasks ORDER BY done ASC, created_at DESC"
            if include_done
            else "SELECT id, title, done, created_at FROM user_tasks WHERE done = FALSE ORDER BY created_at DESC"
        )
        async with pool.acquire() as conn:
            rows = await conn.fetch(query)
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "done": bool(r["done"]),
                "created_at": _normalize_row(r)["created_at"],
            }
            for r in rows
        ]

    conn = await get_db_connection()
    try:
        query = (
            "SELECT id, title, done, created_at FROM user_tasks "
            "ORDER BY done ASC, created_at DESC"
            if include_done
            else "SELECT id, title, done, created_at FROM user_tasks "
            "WHERE done = 0 ORDER BY created_at DESC"
        )
        cursor = await conn.execute(query)
        rows = await cursor.fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "done": bool(row["done"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]
    finally:
        await conn.close()


async def create_task(title: str) -> dict[str, Any]:
    """Create a personal task record."""
    tid = str(uuid.uuid4())
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO user_tasks (id, title, done) VALUES ($1, $2, FALSE)",
                tid,
                title,
            )
            row = await conn.fetchrow(
                "SELECT id, title, done, created_at FROM user_tasks WHERE id = $1",
                tid,
            )
        norm = _normalize_row(row) if row else {"id": tid, "title": title, "done": False, "created_at": None}
        norm["done"] = bool(norm["done"])
        return norm

    conn = await get_db_connection()
    try:
        await conn.execute(
            "INSERT INTO user_tasks (id, title, done) VALUES (?, ?, 0)",
            (tid, title),
        )
        await conn.commit()
        cursor = await conn.execute(
            "SELECT id, title, done, created_at FROM user_tasks WHERE id = ?",
            (tid,),
        )
        row = await cursor.fetchone()
        return {
            "id": row["id"],
            "title": row["title"],
            "done": bool(row["done"]),
            "created_at": row["created_at"],
        }
    finally:
        await conn.close()


async def set_task_done(task_id: str, done: bool) -> dict[str, Any] | None:
    """Toggle completion status for a personal task."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "UPDATE user_tasks SET done = $1 WHERE id = $2 RETURNING id, title, done, created_at",
                done,
                task_id,
            )
        if not row:
            return None
        norm = _normalize_row(row)
        norm["done"] = bool(norm["done"])
        return norm

    conn = await get_db_connection()
    try:
        cursor = await conn.execute(
            "UPDATE user_tasks SET done = ? WHERE id = ?",
            (1 if done else 0, task_id),
        )
        await conn.commit()
        if cursor.rowcount == 0:
            return None
        fetch = await conn.execute(
            "SELECT id, title, done, created_at FROM user_tasks WHERE id = ?",
            (task_id,),
        )
        row = await fetch.fetchone()
        return (
            {
                "id": row["id"],
                "title": row["title"],
                "done": bool(row["done"]),
                "created_at": row["created_at"],
            }
            if row
            else None
        )
    finally:
        await conn.close()


async def delete_task(task_id: str) -> bool:
    """Delete a personal task."""
    if is_postgres_enabled():
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            res = await conn.execute("DELETE FROM user_tasks WHERE id = $1", task_id)
        return res.endswith("1")

    conn = await get_db_connection()
    try:
        cursor = await conn.execute("DELETE FROM user_tasks WHERE id = ?", (task_id,))
        await conn.commit()
        return cursor.rowcount > 0
    finally:
        await conn.close()
