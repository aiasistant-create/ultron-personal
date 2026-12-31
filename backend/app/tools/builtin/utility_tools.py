"""Keyless Utility Tools: Scannable QR Code Generator & World Timezone Converter."""

import json
import time
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from app.core.security import contains_sensitive_data
from app.tools.base import BaseTool, RiskLevel, ToolResult

TIMEZONE_ALIASES = {
    "IST": "Asia/Kolkata",
    "INDIA": "Asia/Kolkata",
    "EST": "America/New_York",
    "EDT": "America/New_York",
    "PST": "America/Los_Angeles",
    "PDT": "America/Los_Angeles",
    "CST": "America/Chicago",
    "GMT": "Europe/London",
    "UK": "Europe/London",
    "DUBAI": "Asia/Dubai",
    "GST": "Asia/Dubai",
    "TOKYO": "Asia/Tokyo",
    "JST": "Asia/Tokyo",
    "SINGAPORE": "Asia/Singapore",
    "SGT": "Asia/Singapore",
    "UTC": "UTC",
}

FALLBACK_OFFSETS = {
    "Asia/Kolkata": ("IST", timedelta(hours=5, minutes=30)),
    "America/New_York": ("EST", timedelta(hours=-5)),
    "America/Los_Angeles": ("PST", timedelta(hours=-8)),
    "America/Chicago": ("CST", timedelta(hours=-6)),
    "Europe/London": ("GMT", timedelta(hours=0)),
    "Asia/Dubai": ("GST", timedelta(hours=4)),
    "Asia/Tokyo": ("JST", timedelta(hours=9)),
    "Asia/Singapore": ("SGT", timedelta(hours=8)),
    "UTC": ("UTC", timedelta(hours=0)),
}


def _resolve_tz(raw_name: str) -> tuple[str, tzinfo]:
    """Resolve IANA ZoneInfo with Windows-safe fallback fixed offsets."""
    canonical = TIMEZONE_ALIASES.get(raw_name.strip().upper(), raw_name.strip())
    if canonical == "UTC":
        return "UTC", UTC
    try:
        return canonical, ZoneInfo(canonical)
    except ZoneInfoNotFoundError:
        if canonical in FALLBACK_OFFSETS:
            abbr, offset = FALLBACK_OFFSETS[canonical]
            return canonical, timezone(offset, name=abbr)
        raise


class QrCodeArgs(BaseModel):
    """Arguments for generating a QR code image inside chat."""

    model_config = ConfigDict(extra="forbid")

    data: str = Field(..., min_length=1, max_length=400, description="URL or plain text to encode as QR.")


class TimezoneConvertArgs(BaseModel):
    """Arguments for converting time between timezones."""

    model_config = ConfigDict(extra="forbid")

    from_tz: str = Field(default="IST", min_length=2, max_length=40, description="Source timezone (e.g. 'IST', 'UTC', 'America/New_York').")
    to_tz: str = Field(default="EST", min_length=2, max_length=40, description="Target timezone (e.g. 'EST', 'Europe/London', 'Asia/Tokyo').")
    time_iso: str = Field(default="", max_length=32, description="Optional ISO time in source timezone (e.g. '2026-12-31T18:00'). Defaults to current time.")


class GenerateQrCodeTool(BaseTool):
    """Generate a scannable QR code image directly in ULTRON chat."""

    name = "generate_qr_code"
    description = "Create a scannable QR code image for any URL or text (keyless)."
    risk_level = RiskLevel.READ_ONLY
    args_schema = QrCodeArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        raw = args.data.strip()
        if contains_sensitive_data(raw):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Refused: sensitive secrets cannot be encoded into external QR links.",
                error_code="SECRET_BLOCKED",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=360x360&data={quote(raw, safe='')}"
        payload = {
            "action": "show_image",
            "url": qr_url,
            "prompt": f"QR code for {raw[:80]}",
            "label": "Open QR Code",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class ConvertTimezoneTool(BaseTool):
    """Convert current or specified time accurately across world timezones."""

    name = "convert_timezone"
    description = "Convert a date/time or get the current time across world timezones (IST, EST, PST, UTC, London, Dubai, Tokyo)."
    risk_level = RiskLevel.READ_ONLY
    args_schema = TimezoneConvertArgs
    timeout_seconds = 2.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        try:
            src_name, src_tz = _resolve_tz(args.from_tz)
            dst_name, dst_tz = _resolve_tz(args.to_tz)
        except ZoneInfoNotFoundError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Unknown timezone: {exc}",
                error_code="INVALID_TIMEZONE",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if args.time_iso.strip():
            try:
                naive = datetime.fromisoformat(args.time_iso.strip().replace("Z", ""))
            except ValueError:
                return ToolResult(
                    tool_name=self.name,
                    call_id=call_id,
                    success=False,
                    output="Invalid time_iso format. Use 'YYYY-MM-DDTHH:MM'.",
                    error_code="INVALID_DATETIME",
                    execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
                )
            src_dt = naive.replace(tzinfo=src_tz) if naive.tzinfo is None else naive.astimezone(src_tz)
        else:
            src_dt = datetime.now(src_tz)

        dst_dt = src_dt.astimezone(dst_tz)
        payload = {
            "from_timezone": src_name,
            "from_time": src_dt.strftime("%Y-%m-%d %I:%M %p %Z"),
            "to_timezone": dst_name,
            "to_time": dst_dt.strftime("%Y-%m-%d %I:%M %p %Z"),
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
