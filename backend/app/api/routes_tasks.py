"""Personal Tasks REST API Endpoints (Passcode Protected)."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth import require_access_key
from app.core.security import contains_sensitive_data
from app.db.models import create_task, delete_task, list_tasks, set_task_done

router = APIRouter(
    prefix="/api/tasks",
    tags=["Tasks"],
    dependencies=[Depends(require_access_key)],
)


class CreateTaskRequest(BaseModel):
    """Request body for adding a task."""

    title: str = Field(..., min_length=1, max_length=200)


class UpdateTaskRequest(BaseModel):
    """Request body for toggling task completion."""

    done: bool


@router.get("")
async def get_tasks(include_done: bool = True) -> list[dict[str, Any]]:
    """List personal tasks."""
    return await list_tasks(include_done=include_done)


@router.post("")
async def add_task(request: CreateTaskRequest) -> dict[str, Any]:
    """Create a new non-sensitive personal task."""
    title = request.title.strip()
    if contains_sensitive_data(title):
        raise HTTPException(
            status_code=400,
            detail="Sensitive credentials or secrets cannot be stored in tasks.",
        )
    return await create_task(title=title)


@router.patch("/{task_id}")
async def update_task(task_id: str, request: UpdateTaskRequest) -> dict[str, Any]:
    """Mark a task as completed or pending."""
    updated = await set_task_done(task_id=task_id, done=request.done)
    if not updated:
        raise HTTPException(status_code=404, detail="Task not found.")
    return updated


@router.delete("/{task_id}")
async def remove_task(task_id: str) -> dict[str, bool]:
    """Delete a personal task."""
    deleted = await delete_task(task_id=task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found.")
    return {"deleted": True}
