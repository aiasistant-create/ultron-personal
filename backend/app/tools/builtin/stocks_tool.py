"""Stock Quote Tool (Read-Only, Info Only — Not Financial Advice)."""

import json
import re
import time

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

SYMBOL_PATTERN = re.compile(r"^[A-Za-z0-9.\-^]{1,15}$")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,*/*",
}

LEGACY_TICKER_ALIASES = {
    "TATAMOTORS.NS": "TMPV.NS",
    "TATAMOTORS": "TMPV.NS",
    "TATA": "TMPV.NS",
}

CNBC_INDEX_MAP = {
    "^NSEI": ".NSEI",
    "^BSESN": ".BSESN",
    "^GSPC": ".SPX",
    "^IXIC": ".IXIC",
    "^DJI": ".DJI",
}


def _to_cnbc_symbol(symbol: str) -> str:
    """Convert Yahoo-style ticker symbols to CNBC quote API format."""
    if symbol in CNBC_INDEX_MAP:
        return CNBC_INDEX_MAP[symbol]
    if symbol.endswith(".NS"):
        return f"{symbol[:-3]}-IN"
    return symbol


def _parse_float(value: object) -> float | None:
    """Parse formatted numeric quote strings like '1,221.00' or '-0.76%'."""
    if value is None:
        return None
    cleaned = str(value).replace(",", "").replace("%", "").strip()
    if not cleaned or cleaned in {"--", "N/A", "nan"}:
        return None
    try:
        num = float(cleaned)
    except ValueError:
        return None
    return num


class StockQuoteArgs(BaseModel):
    """Arguments for fetching a stock or index quote."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(
        ...,
        min_length=1,
        max_length=15,
        description=(
            "Ticker symbol (e.g. 'NVDA', 'AAPL', 'TSLA' for US; "
            "'RELIANCE.NS', 'TCS.NS', 'TMPV.NS' for Tata Motors, "
            "'TATASTEEL.NS', 'INFY.NS' for NSE India; '^NSEI' for Nifty 50)."
        ),
    )


class GetStockQuoteTool(BaseTool):
    """Fetch a public delayed stock quote for informational purposes only."""

    name = "get_stock_quote"
    description = (
        "Fetch latest delayed stock price, daily change, high/low, and currency for a ticker "
        "symbol (US or Indian NSE .NS, e.g. TMPV.NS for Tata Motors, TCS.NS, TATASTEEL.NS, "
        "RELIANCE.NS). Informational only — never give financial advice."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = StockQuoteArgs
    timeout_seconds = 8.0

    async def _fetch_yahoo_quote(
        self, client: httpx.AsyncClient, symbol: str
    ) -> tuple[dict | None, str | None]:
        """Try fetching quote data from Yahoo Finance chart API."""
        url = f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
        try:
            res = await client.get(url, params={"interval": "1d", "range": "5d"})
        except httpx.HTTPError as exc:
            return None, f"NETWORK_ERROR:{type(exc).__name__}"

        if res.status_code != 200:
            return None, f"HTTP_{res.status_code}"

        data = res.json()
        results = (data.get("chart") or {}).get("result") or []
        if not results:
            return None, "SYMBOL_NOT_FOUND"

        meta = results[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
        change = round(price - prev_close, 2) if (price is not None and prev_close) else None
        change_pct = (
            round(((price - prev_close) / prev_close) * 100, 2)
            if (price is not None and prev_close)
            else None
        )
        return {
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
        }, None

    async def _fetch_cnbc_quote(
        self, client: httpx.AsyncClient, original_symbol: str
    ) -> dict | None:
        """Fallback to CNBC public JSON quote endpoint when Yahoo blocks cloud IPs."""
        cnbc_sym = _to_cnbc_symbol(original_symbol)
        url = (
            "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
            f"?symbols={cnbc_sym}&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json"
        )
        try:
            res = await client.get(url)
        except httpx.HTTPError:
            return None

        if res.status_code != 200:
            return None

        quotes = (res.json().get("FormattedQuoteResult") or {}).get("FormattedQuote") or []
        if not quotes:
            return None
        q = quotes[0]
        if q.get("code") not in (None, 0):
            return None

        price = _parse_float(q.get("last"))
        if price is None:
            return None
        high = _parse_float(q.get("high"))
        low = _parse_float(q.get("low"))
        return {
            "symbol": original_symbol,
            "name": q.get("name") or q.get("altName") or q.get("shortName") or original_symbol,
            "exchange": q.get("exchange"),
            "currency": q.get("currencyCode"),
            "price": price,
            "previous_close": _parse_float(q.get("previous_day_closing")),
            "change": _parse_float(q.get("change")),
            "change_percent": _parse_float(q.get("change_pct")),
            "day_high": high if high and high > 0 else None,
            "day_low": low if low and low > 0 else None,
            "disclaimer": "Informational quote only — not financial advice.",
        }

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        raw_symbol = args.symbol.strip().upper()
        if not SYMBOL_PATTERN.match(raw_symbol):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid ticker symbol format.",
                error_code="INVALID_SYMBOL",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        symbol = LEGACY_TICKER_ALIASES.get(raw_symbol, raw_symbol)
        async with httpx.AsyncClient(timeout=3.5, headers=BROWSER_HEADERS) as client:
            payload, err = await self._fetch_yahoo_quote(client, symbol)
            if payload is None:
                payload = await self._fetch_cnbc_quote(client, symbol)

        if payload is not None:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=True,
                output=json.dumps(payload, ensure_ascii=False),
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if err and err.startswith("NETWORK_ERROR:"):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Could not reach stock quote service ({err.split(':', 1)[1]}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if err == "SYMBOL_NOT_FOUND":
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No quote data found for symbol '{symbol}'. Try adding '.NS' for NSE stocks.",
                error_code="SYMBOL_NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=False,
            output=f"Stock lookup failed ({err or 'UPSTREAM_ERROR'}) for '{symbol}'.",
            error_code="UPSTREAM_ERROR",
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
