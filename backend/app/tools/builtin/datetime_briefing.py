"""Daily Briefing Tool (date/time IST, memories, tasks, integration readiness)."""

import json
import time
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict

from app.core.config import get_settings
from app.core.security import sanitize_sensitive_content
from app.db.models import list_memories, list_tasks
from app.tools.base import BaseTool, RiskLevel, ToolResult

IST = timezone(timedelta(hours=5, minutes=30))


class EmptyArgs(BaseModel):
    """No input arguments required."""

    model_config = ConfigDict(extra="forbid")


class GetDailyBriefingTool(BaseTool):
    """Provides a structured daily briefing using current IST time, tasks, and memories."""

    name = "get_daily_briefing"
    description = (
        "Return a daily briefing containing current India Standard Time (IST) date/time, "
        "saved personal memories, pending tasks, and which external integrations are configured."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = EmptyArgs
    timeout_seconds = 5.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        settings = get_settings()
        now_ist = datetime.now(IST)
        memories = await list_memories()
        pending_tasks = await list_tasks(include_done=False)

        payload = {
            "local_time_ist": now_ist.strftime("%A, %d %B %Y %I:%M %p IST"),
            "pending_tasks_count": len(pending_tasks),
            "pending_tasks": [t["title"] for t in pending_tasks[:10]],
            "memory_facts_count": len(memories),
            "memory_facts": {
                m["key"]: sanitize_sensitive_content(str(m["value"])) for m in memories[:10]
            },
            "integrations": {
                "gemini": bool(settings.GEMINI_ENABLED and settings.GEMINI_API_KEY),
                "elevenlabs_tts": bool(
                    settings.ELEVENLABS_ENABLED
                    and settings.ELEVENLABS_API_KEY
                    and settings.ELEVENLABS_VOICE_ID
                ),
                "youtube_easy_mode": bool(
                    settings.YOUTUBE_API_KEY and settings.YOUTUBE_CHANNEL_ID
                ),
                "calendar_ical_easy_mode": bool(settings.GOOGLE_CALENDAR_ICAL_URL),
                "stocks_quote": True,
            },
        }
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=elapsed,
        )
