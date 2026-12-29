"""Read-Only Memory & Task Inspection Tools."""

import json
import time

from pydantic import BaseModel, ConfigDict, Field

from app.core.security import sanitize_sensitive_content
from app.db.models import list_memories, list_tasks
from app.tools.base import BaseTool, RiskLevel, ToolResult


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
