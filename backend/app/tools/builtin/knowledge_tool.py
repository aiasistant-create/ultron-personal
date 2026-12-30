"""Keyless Encyclopedia & Instant Answer Knowledge Tool (Wikipedia + DuckDuckGo)."""

import json
import time
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

HEADERS = {"User-Agent": "AMBROSE-Personal-Assistant/0.1 (contact@ultron.local)"}


class KnowledgeArgs(BaseModel):
    """Arguments for factual knowledge lookup."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Topic, person, company, science concept, or term to look up.",
    )


class SearchKnowledgeTool(BaseTool):
    """Fetch factual knowledge summaries via Wikipedia REST API and DuckDuckGo Instant Answer."""

    name = "search_knowledge"
    description = (
        "Look up verified encyclopedia facts, biographies, history, organizations, or "
        "technical concepts using Wikipedia and DuckDuckGo Instant Answer (keyless, read-only)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = KnowledgeArgs
    timeout_seconds = 8.0

    async def _fetch_wikipedia(self, client: httpx.AsyncClient, query: str) -> dict | None:
        slug = quote(query.replace(" ", "_"))
        res = await client.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}")
        if res.status_code == 404:
            search_res = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "opensearch",
                    "search": query,
                    "limit": 1,
                    "namespace": 0,
                    "format": "json",
                },
            )
            if search_res.status_code == 200:
                arr = search_res.json()
                titles = arr[1] if isinstance(arr, list) and len(arr) > 1 else []
                if titles:
                    slug = quote(str(titles[0]).replace(" ", "_"))
                    res = await client.get(
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
                    )
        if res.status_code != 200:
            return None
        data = res.json()
        extract = (data.get("extract") or "").strip()
        if not extract:
            return None
        return {
            "source": "Wikipedia",
            "title": data.get("title") or query,
            "summary": extract[:1500],
            "url": ((data.get("content_urls") or {}).get("desktop") or {}).get("page"),
        }

    async def _fetch_duckduckgo(self, client: httpx.AsyncClient, query: str) -> dict | None:
        res = await client.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
        )
        if res.status_code != 200:
            return None
        data = res.json()
        text = (data.get("AbstractText") or "").strip()
        if not text:
            return None
        return {
            "source": data.get("AbstractSource") or "DuckDuckGo",
            "title": data.get("Heading") or query,
            "summary": text[:1500],
            "url": data.get("AbstractURL") or None,
        }

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        query = " ".join(args.query.strip().split())
        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                headers=HEADERS,
                follow_redirects=True,
            ) as client:
                payload = await self._fetch_wikipedia(client, query)
                if payload is None:
                    payload = await self._fetch_duckduckgo(client, query)
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Knowledge lookup unreachable ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if payload is None:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No direct encyclopedia summary found for '{query}'.",
                error_code="NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
