"""Live News Headlines Tool via Google News RSS (Keyless, Read-Only)."""

import json
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult


def parse_rss_headlines(xml_text: str, limit: int = 5) -> list[dict[str, str | None]]:
    """Safely parse RSS XML into top headline entries without DTD/entity expansion."""
    if not xml_text or "<!DOCTYPE" in xml_text.upper() or "<!ENTITY" in xml_text.upper():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    items: list[dict[str, str | None]] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        pub_date = (item.findtext("pubDate") or "").strip() or None
        source_el = item.find("source")
        source = (source_el.text or "").strip() if source_el is not None and source_el.text else None
        items.append({"title": title, "source": source, "published": pub_date})
        if len(items) >= limit:
            break
    return items


class NewsHeadlinesArgs(BaseModel):
    """Arguments for fetching top news headlines."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(
        default="",
        max_length=80,
        description=(
            "Optional search topic (e.g. 'AI technology', 'India markets', 'cricket'). "
            "Leave empty for top India & global headlines."
        ),
    )
    limit: int = Field(
        default=5,
        ge=1,
        le=8,
        description="Number of headlines to return (1-8, default 5).",
    )


class GetNewsHeadlinesTool(BaseTool):
    """Fetch top recent news headlines via public Google News RSS."""

    name = "get_news_headlines"
    description = (
        "Fetch latest top news headlines (general India/world or for a specific topic such as "
        "AI, tech, business, or sports). Keyless and read-only."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = NewsHeadlinesArgs
    timeout_seconds = 6.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        topic = args.topic.strip()
        if topic:
            url = (
                "https://news.google.com/rss/search"
                f"?q={quote_plus(topic)}&hl=en-IN&gl=IN&ceid=IN:en"
            )
        else:
            url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"

        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                headers={"User-Agent": "Mozilla/5.0"},
                follow_redirects=True,
            ) as client:
                res = await client.get(url)
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"News feed unreachable ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"News feed returned HTTP {res.status_code}.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        headlines = parse_rss_headlines(res.text[:500_000], limit=args.limit)
        payload = {
            "topic": topic or "Top Headlines (India & Global)",
            "count": len(headlines),
            "headlines": headlines,
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
