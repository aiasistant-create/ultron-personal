"""Live Currency Exchange Rate Tool (Keyless, Read-Only)."""

import json
import re
import time

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


class CurrencyRateArgs(BaseModel):
    """Arguments for currency exchange rate lookup and conversion."""

    model_config = ConfigDict(extra="forbid")

    base_currency: str = Field(
        default="USD",
        min_length=3,
        max_length=3,
        description="3-letter ISO currency code to convert from (e.g. 'USD', 'EUR', 'GBP').",
    )
    target_currency: str = Field(
        default="INR",
        min_length=3,
        max_length=3,
        description="3-letter ISO currency code to convert to (e.g. 'INR', 'USD', 'JPY').",
    )
    amount: float = Field(
        default=1.0,
        gt=0.0,
        le=1_000_000_000.0,
        description="Positive numeric amount in base_currency to convert (default 1.0).",
    )


class GetCurrencyRateTool(BaseTool):
    """Fetch live foreign exchange rates and convert amounts."""

    name = "get_currency_rate"
    description = (
        "Fetch real-time foreign exchange rates and convert an amount between currencies "
        "(e.g. USD to INR, EUR to INR, GBP to USD). Keyless and informational."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = CurrencyRateArgs
    timeout_seconds = 6.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        base = args.base_currency.strip().upper()
        target = args.target_currency.strip().upper()
        if not CURRENCY_PATTERN.match(base) or not CURRENCY_PATTERN.match(target):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Currency codes must be 3 uppercase letters (e.g. USD, INR).",
                error_code="INVALID_CURRENCY",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        url = f"https://open.er-api.com/v6/latest/{base}"
        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                headers={"User-Agent": "Mozilla/5.0"},
            ) as client:
                res = await client.get(url)
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Currency rate service unreachable ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Currency API returned HTTP {res.status_code} for '{base}'.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        data = res.json()
        rates = data.get("rates") or {}
        if target not in rates:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Target currency '{target}' not found in rates for '{base}'.",
                error_code="CURRENCY_NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        rate = float(rates[target])
        converted = round(float(args.amount) * rate, 4)
        payload = {
            "base_currency": base,
            "target_currency": target,
            "amount": float(args.amount),
            "rate": round(rate, 4),
            "converted_amount": converted,
            "updated_utc": data.get("time_last_update_utc"),
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
