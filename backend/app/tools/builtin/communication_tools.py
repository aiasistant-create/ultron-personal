"""Email Compose / SMTP Send & Google Calendar Event Creator Tools."""

import json
import re
import time
from datetime import datetime, timedelta
from urllib.parse import quote, quote_plus

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.core.security import contains_sensitive_data
from app.tools.base import BaseTool, RiskLevel, ToolResult

EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class SendEmailArgs(BaseModel):
    """Arguments for sending or drafting an email."""

    model_config = ConfigDict(extra="forbid")

    to_email: str = Field(..., min_length=5, max_length=120, description="Recipient email address.")
    subject: str = Field(..., min_length=1, max_length=150, description="Email subject line.")
    body: str = Field(..., min_length=1, max_length=4000, description="Plain-text email body.")


class CalendarEventArgs(BaseModel):
    """Arguments for creating a Google Calendar event link."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=120, description="Meeting or event title.")
    start_iso: str = Field(
        ...,
        min_length=10,
        max_length=32,
        description="Start date/time in ISO format (e.g. '2026-12-31T16:00' or '2026-12-31T16:00:00').",
    )
    duration_minutes: int = Field(default=60, ge=15, le=480, description="Event length in minutes.")
    details: str = Field(default="", max_length=500, description="Optional event notes or agenda.")
    location: str = Field(default="", max_length=120, description="Optional meeting link or place.")


class SendEmailTool(BaseTool):
    """Prepare a confirmation-gated SMTP email send or pre-filled Gmail compose button."""

    name = "send_email"
    description = (
        "Send an email via server SMTP (when configured, with owner click confirmation) OR "
        "open Gmail pre-filled with recipient, subject, and body ready to send (zero config)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = SendEmailArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        to_addr = args.to_email.strip()
        if not EMAIL_PATTERN.match(to_addr):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid recipient email address.",
                error_code="INVALID_EMAIL",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        if contains_sensitive_data(args.subject) or contains_sensitive_data(args.body):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Blocked: sensitive credentials cannot be placed in automated emails.",
                error_code="SECRET_BLOCKED",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        settings = get_settings()
        has_smtp = bool(
            (settings.SMTP_USER or "").strip() and (settings.SMTP_APP_PASSWORD or "").strip()
        )
        if has_smtp:
            payload = {
                "action": "send_email",
                "to_email": to_addr,
                "subject": args.subject.strip(),
                "body": args.body.strip(),
                "requires_confirmation": True,
                "label": f"Confirm Send Email to {to_addr}",
            }
        else:
            gmail_url = (
                "https://mail.google.com/mail/?view=cm&fs=1"
                f"&to={quote(to_addr)}"
                f"&su={quote_plus(args.subject.strip())}"
                f"&body={quote_plus(args.body.strip())}"
            )
            payload = {
                "action": "open_url",
                "url": gmail_url,
                "requires_confirmation": True,
                "label": f"Open Gmail Draft to {to_addr}",
            }

        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class CreateCalendarEventTool(BaseTool):
    """Create a Google Calendar pre-filled event link (works without OAuth setup)."""

    name = "create_calendar_event"
    description = (
        "Schedule or add an event/meeting to Google Calendar by opening Google Calendar "
        "pre-filled with title, date/time, duration, and details (no OAuth required)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = CalendarEventArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        raw_start = args.start_iso.strip().replace("Z", "")
        try:
            dt_start = datetime.fromisoformat(raw_start)
        except ValueError:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid start_iso date/time. Use ISO format like '2026-12-31T16:00'.",
                error_code="INVALID_DATETIME",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        dt_end = dt_start + timedelta(minutes=args.duration_minutes)
        dates_param = f"{dt_start.strftime('%Y%m%dT%H%M%S')}/{dt_end.strftime('%Y%m%dT%H%M%S')}"
        cal_url = (
            "https://calendar.google.com/calendar/render?action=TEMPLATE"
            f"&text={quote_plus(args.title.strip())}"
            f"&dates={dates_param}"
            f"&details={quote_plus(args.details.strip())}"
            f"&location={quote_plus(args.location.strip())}"
        )
        payload = {
            "action": "open_url",
            "url": cal_url,
            "requires_confirmation": False,
            "label": f"Add '{args.title.strip()[:28]}' to Calendar",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
