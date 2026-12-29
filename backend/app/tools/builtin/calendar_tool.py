"""Easy-Mode Google Calendar Tool (Read-Only Private iCal URL — No OAuth Required)."""

import json
import time
from datetime import UTC, datetime, timedelta, timezone

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.tools.base import BaseTool, RiskLevel, ToolResult

IST = timezone(timedelta(hours=5, minutes=30))


class CalendarEventsArgs(BaseModel):
    """Arguments for listing upcoming calendar events."""

    model_config = ConfigDict(extra="forbid")

    days_ahead: int = Field(
        default=7,
        ge=1,
        le=30,
        description="Number of upcoming days to inspect (1-30).",
    )


def _parse_ical_datetime(raw: str) -> datetime | None:
    """Parse standard iCal DTSTART values (UTC 'Z', local YYYYMMDDTHHMMSS, or all-day YYYYMMDD)."""
    val = raw.strip()
    try:
        if val.endswith("Z") and len(val) >= 15:
            return datetime.strptime(val, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if "T" in val and len(val) >= 15:
            return datetime.strptime(val[:15], "%Y%m%dT%H%M%S").replace(tzinfo=IST)
        if len(val) == 8 and val.isdigit():
            return datetime.strptime(val, "%Y%m%d").replace(tzinfo=IST)
    except ValueError:
        return None
    return None


def parse_ical_events(ical_text: str, now_utc: datetime, days_ahead: int) -> list[dict[str, str]]:
    """Lightweight pure-Python parser for VEVENT entries in an iCal feed."""
    # Unfold RFC 5545 folded lines
    unfolded = ical_text.replace("\r\n ", "").replace("\r\n\t", "").replace("\n ", "").replace("\n\t", "")
    lines = unfolded.splitlines()
    cutoff = now_utc + timedelta(days=days_ahead)
    events: list[tuple[datetime, dict[str, str]]] = []

    in_event = False
    current: dict[str, str] = {}
    for line in lines:
        if line == "BEGIN:VEVENT":
            in_event = True
            current = {}
            continue
        if line == "END:VEVENT" and in_event:
            in_event = False
            dt_raw = current.get("DTSTART", "")
            dt = _parse_ical_datetime(dt_raw)
            if dt and (now_utc - timedelta(hours=12)) <= dt.astimezone(UTC) <= cutoff:
                events.append(
                    (
                        dt.astimezone(UTC),
                        {
                            "summary": current.get("SUMMARY", "Untitled event"),
                            "start_ist": dt.astimezone(IST).strftime("%a, %d %b %Y %I:%M %p IST"),
                            "location": current.get("LOCATION", ""),
                        },
                    )
                )
            continue
        if in_event and ":" in line:
            key_part, value = line.split(":", 1)
            key = key_part.split(";", 1)[0].upper()
            if key in ("DTSTART", "SUMMARY", "LOCATION"):
                current[key] = value.replace("\\,", ",").replace("\\n", " ").strip()

    events.sort(key=lambda item: item[0])
    return [ev for _, ev in events[:20]]


class GetCalendarEventsTool(BaseTool):
    """List upcoming events from a private read-only Google Calendar iCal URL."""

    name = "get_calendar_events"
    description = (
        "List upcoming calendar meetings/events from GOOGLE_CALENDAR_ICAL_URL "
        "(read-only secret iCal address from Google Calendar Settings — no OAuth required)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = CalendarEventsArgs
    timeout_seconds = 5.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        settings = get_settings()
        ical_url = (settings.GOOGLE_CALENDAR_ICAL_URL or "").strip()

        if not ical_url:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=(
                    "Calendar integration is not configured yet. Easy mode (no OAuth): "
                    "Google Calendar Settings → Integrate calendar → copy 'Secret address in iCal format' "
                    "and set GOOGLE_CALENDAR_ICAL_URL in backend/.env."
                ),
                error_code="NOT_CONFIGURED",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if not ical_url.startswith("https://"):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="GOOGLE_CALENDAR_ICAL_URL must use HTTPS.",
                error_code="INVALID_CONFIG",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        try:
            async with httpx.AsyncClient(timeout=4.5, follow_redirects=True) as client:
                res = await client.get(ical_url)
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Calendar feed connectivity error ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Calendar feed returned HTTP {res.status_code}.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        upcoming = parse_ical_events(
            res.text,
            now_utc=datetime.now(UTC),
            days_ahead=args.days_ahead,
        )
        payload = {
            "days_ahead": args.days_ahead,
            "events_count": len(upcoming),
            "events": upcoming,
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
