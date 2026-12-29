"""Stock Quote Tool (Read-Only, Info Only — Not Financial Advice)."""

import json
import re
import time

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

SYMBOL_PATTERN = re.compile(r"^[A-Za-z0-9.\-^]{1,15}$")


class StockQuoteArgs(BaseModel):
    """Arguments for fetching a stock or index quote."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(
        ...,
        min_length=1,
        max_length=15,
        description=(
            "Ticker symbol (e.g. 'NVDA', 'AAPL', 'TSLA' for US; "
            "'RELIANCE.NS', 'TCS.NS', 'INFY.NS' for NSE India; '^NSEI' for Nifty 50)."
        ),
    )


class GetStockQuoteTool(BaseTool):
    """Fetch a public delayed stock quote for informational purposes only."""

    name = "get_stock_quote"
    description = (
        "Fetch latest delayed stock price, daily change, high/low, and currency for a ticker "
        "symbol (US or Indian NSE .NS). Informational only — never give financial advice."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = StockQuoteArgs
    timeout_seconds = 5.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        symbol = args.symbol.strip().upper()
        if not SYMBOL_PATTERN.match(symbol):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid ticker symbol format.",
                error_code="INVALID_SYMBOL",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                headers={"User-Agent": "ULTRON-Personal-Assistant/1.0"},
            ) as client:
                res = await client.get(url, params={"interval": "1d", "range": "5d"})
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Could not reach stock quote service ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Stock lookup returned HTTP {res.status_code} for '{symbol}'.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        data = res.json()
        results = (data.get("chart") or {}).get("result") or []
        if not results:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No quote data found for symbol '{symbol}'. Try adding '.NS' for NSE stocks.",
                error_code="SYMBOL_NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        meta = results[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
        change = round(price - prev_close, 2) if (price is not None and prev_close) else None
        change_pct = (
            round(((price - prev_close) / prev_close) * 100, 2)
            if (price is not None and prev_close)
            else None
        )

        payload = {
            "symbol": meta.get("symbol", symbol),
            "name": meta.get("longName") or meta.get("shortName") or symbol,
            "exchange": meta.get("fullExchangeName") or meta.get("exchangeName"),
            "currency": meta.get("currency"),
            "price": price,
            "previous_close": prev_close,
            "change": change,
            "change_percent": change_pct,
            "day_high": meta.get("regularMarketDayHigh"),
            "day_low": meta.get("regularMarketDayLow"),
            "disclaimer": "Informational quote only — not financial advice.",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
