"""Long-Term Fact Memory API Endpoints.

Stores user-approved non-sensitive personal facts (name, niche, preferences).
Protected by single-user passcode when APP_ACCESS_KEY is configured.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth import require_access_key
from app.core.security import contains_sensitive_data
from app.db.models import delete_memory, list_memories, upsert_memory

router = APIRouter(
    prefix="/api/memory",
    tags=["Long-Term Memory"],
    dependencies=[Depends(require_access_key)],
)


class MemoryUpsertRequest(BaseModel):
    """Create or update a personal memory fact."""

    key: str = Field(..., min_length=1, max_length=64)
    value: str = Field(..., min_length=1, max_length=1000)


@router.get("")
async def get_all_memories() -> list[dict[str, Any]]:
    """List saved long-term memory facts."""
    return await list_memories()


@router.post("")
async def save_memory(request: MemoryUpsertRequest) -> dict[str, Any]:
    """Save or update a non-sensitive personal memory fact."""
    clean_key = request.key.strip().lower().replace(" ", "_")
    clean_value = request.value.strip()
    if contains_sensitive_data(clean_key) or contains_sensitive_data(clean_value):
        raise HTTPException(
            status_code=400,
            detail="Sensitive credentials or secrets cannot be stored in long-term memory.",
        )
    return await upsert_memory(key=clean_key, value=clean_value)


@router.delete("/{memory_key}")
async def remove_memory(memory_key: str) -> dict[str, bool]:
    """Delete a saved memory fact by key."""
    deleted = await delete_memory(memory_key.strip().lower())
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory fact not found.")
    return {"deleted": True}
