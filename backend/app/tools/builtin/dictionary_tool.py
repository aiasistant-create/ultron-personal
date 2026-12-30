"""Keyless English Dictionary Tool via Free Dictionary API (Read-Only)."""

import json
import re
import time
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

WORD_PATTERN = re.compile(r"^[A-Za-z\-]{1,40}$")


class DictionaryArgs(BaseModel):
    """Arguments for looking up a word definition."""

    model_config = ConfigDict(extra="forbid")

    word: str = Field(
        ...,
        min_length=1,
        max_length=40,
        description="Single English word to define (e.g. 'resilient', 'ephemeral').",
    )


class DefineWordTool(BaseTool):
    """Fetch dictionary definitions, phonetics, examples, and synonyms without API keys."""

    name = "define_word"
    description = (
        "Look up exact English dictionary definitions, phonetics, parts of speech, "
        "usage examples, and synonyms using Free Dictionary API (keyless, read-only)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = DictionaryArgs
    timeout_seconds = 6.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        word = args.word.strip()
        if not WORD_PATTERN.match(word):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Please provide a single alphabetic English word.",
                error_code="INVALID_WORD",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(word.lower())}"
        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                headers={"User-Agent": "AMBROSE-Personal-Assistant/0.1"},
            ) as client:
                res = await client.get(url)
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Dictionary service unreachable ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if res.status_code == 404:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No dictionary entry found for '{word}'.",
                error_code="NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        if res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Dictionary API returned HTTP {res.status_code}.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        entries = res.json()
        if not isinstance(entries, list) or not entries:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No dictionary entry found for '{word}'.",
                error_code="NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        entry = entries[0]
        meanings_out: list[dict[str, object]] = []
        for meaning in (entry.get("meanings") or [])[:3]:
            defs_out = []
            for d in (meaning.get("definitions") or [])[:2]:
                defs_out.append(
                    {
                        "definition": d.get("definition"),
                        "example": d.get("example"),
                    }
                )
            meanings_out.append(
                {
                    "part_of_speech": meaning.get("partOfSpeech"),
                    "definitions": defs_out,
                    "synonyms": (meaning.get("synonyms") or [])[:5],
                }
            )

        payload = {
            "word": entry.get("word") or word,
            "phonetic": entry.get("phonetic"),
            "meanings": meanings_out,
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
