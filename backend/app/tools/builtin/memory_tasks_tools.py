"""Memory & Task Inspection + Safe Write Descriptor Tools."""

import json
import re
import time

from pydantic import BaseModel, ConfigDict, Field

from app.core.security import contains_sensitive_data, sanitize_sensitive_content
from app.db.models import list_memories, list_tasks
from app.tools.base import BaseTool, RiskLevel, ToolResult

KEY_PATTERN = re.compile(r"^[A-Za-z0-9_.\- ]{1,48}$")


class EmptyArgs(BaseModel):
    """No arguments required."""

    model_config = ConfigDict(extra="forbid")


class ListTasksArgs(BaseModel):
    """Arguments for listing user tasks."""

    model_config = ConfigDict(extra="forbid")

    include_done: bool = Field(
        default=False,
        description="Set true to include completed tasks as well as pending ones.",
    )


class SaveMemoryArgs(BaseModel):
    """Arguments for saving a non-sensitive personal preference or fact."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=48, description="Short fact key (e.g. 'coffee_preference', 'city').")
    value: str = Field(..., min_length=1, max_length=300, description="Non-sensitive preference or fact value.")


class AddTaskArgs(BaseModel):
    """Arguments for creating a personal task/reminder."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200, description="Task title or reminder text.")


class CompleteTaskArgs(BaseModel):
    """Arguments for marking a pending user task as done."""

    model_config = ConfigDict(extra="forbid")

    task_query: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="Partial or exact title of the pending task to mark completed.",
    )


class ListUserMemoriesTool(BaseTool):
    """Read saved long-term personal memory facts (sanitized)."""

    name = "list_user_memories"
    description = "List all user-saved long-term personal memory facts (name, niche, preferences)."
    risk_level = RiskLevel.READ_ONLY
    args_schema = EmptyArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        rows = await list_memories()
        safe = [
            {
                "key": r["key"],
                "value": sanitize_sensitive_content(str(r["value"])),
            }
            for r in rows
        ]
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps({"memories": safe}, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class ListUserTasksTool(BaseTool):
    """Read saved personal tasks / to-do items."""

    name = "list_user_tasks"
    description = "List the user's saved personal tasks or to-do reminders."
    risk_level = RiskLevel.READ_ONLY
    args_schema = ListTasksArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        rows = await list_tasks(include_done=args.include_done)
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps({"tasks": rows}, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class SaveUserMemoryTool(BaseTool):
    """Validate and queue a personal long-term memory save action."""

    name = "save_user_memory"
    description = (
        "Save a non-sensitive personal preference or fact to long-term memory when the user says "
        "'remember that...' or 'save my preference...'. Never saves passwords or API keys."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = SaveMemoryArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        key = args.key.strip().lower().replace(" ", "_")
        val = args.value.strip()
        if not KEY_PATTERN.match(key):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid memory key format.",
                error_code="INVALID_KEY",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        if contains_sensitive_data(key) or contains_sensitive_data(val):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Refused: sensitive secrets or credentials cannot be stored in memory.",
                error_code="SECRET_BLOCKED",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        payload = {
            "action": "save_memory",
            "key": key,
            "value": val,
            "label": f"Save Memory: {key}",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class AddUserTaskTool(BaseTool):
    """Validate and queue adding a new personal task/reminder."""

    name = "add_user_task"
    description = (
        "Add a personal task or reminder to the owner's to-do list when asked "
        "(e.g. 'Add task to call Rahul at 5 PM')."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = AddTaskArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        title = " ".join(args.title.strip().split())
        if contains_sensitive_data(title):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Refused: sensitive secrets cannot be saved inside tasks.",
                error_code="SECRET_BLOCKED",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        payload = {
            "action": "add_task",
            "title": title,
            "label": f"Add Task: {title[:32]}",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class CompleteUserTaskTool(BaseTool):
    """Match a pending personal task by title and queue completion."""

    name = "complete_user_task"
    description = "Mark a matching pending personal task as completed/done."
    risk_level = RiskLevel.READ_ONLY
    args_schema = CompleteTaskArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        query = args.task_query.strip().lower()
        pending = await list_tasks(include_done=False)
        match = next(
            (t for t in pending if query in str(t.get("title", "")).lower()),
            None,
        )
        if not match:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No pending task matching '{args.task_query}'.",
                error_code="TASK_NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        title = str(match["title"])
        payload = {
            "action": "complete_task",
            "task_id": str(match["id"]),
            "title": title,
            "label": f"Complete Task: {title[:30]}",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
