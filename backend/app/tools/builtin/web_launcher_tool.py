"""Safe Web & YouTube Browser Launcher Tool (HTTPS-Only, Read-Only Action)."""

import ipaddress
import json
import time
from urllib.parse import quote, quote_plus, urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.tools.base import BaseTool, RiskLevel, ToolResult

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


def _is_safe_public_https_url(raw_url: str) -> bool:
    """Validate that raw_url is public HTTPS (blocks file://, localhost, private IPs)."""
    if not raw_url or len(raw_url) > 300:
        return False
    try:
        parsed = urlparse(raw_url.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower().strip(".")
    if host in {"localhost"} or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except ValueError:
        if "." not in host:
            return False
    return True


class OpenWebUrlArgs(BaseModel):
    """Arguments for opening a safe website or searching/playing YouTube or music."""

    model_config = ConfigDict(extra="forbid")

    site: str = Field(
        default="youtube",
        min_length=2,
        max_length=32,
        description=(
            "Target destination: 'youtube', 'youtube_music', 'youtube_channel', "
            "'spotify', 'google', 'gmail', 'calendar', 'github', 'maps', or 'custom'."
        ),
    )
    query: str = Field(
        default="",
        max_length=120,
        description="Optional search query or song/video mood (e.g. 'old soothing Hindi songs').",
    )
    url: str = Field(
        default="",
        max_length=300,
        description="Optional explicit https:// URL when site is 'custom'.",
    )


class OpenWebUrlTool(BaseTool):
    """Generate a safe browser-open action for YouTube, music, or trusted HTTPS sites."""

    name = "open_web_url"
    description = (
        "Safely open a website, YouTube, YouTube Music, Spotify, or search/play a video or "
        "music query in the owner's browser. When YouTube is requested with a song or mood query, "
        "resolves a direct playable YouTube video if configured, otherwise opens YouTube search."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = OpenWebUrlArgs
    timeout_seconds = 6.0

    async def _resolve_top_youtube_video(self, query: str) -> tuple[str, str | None] | None:
        """Resolve top playable YouTube video via YouTube Data API v3 when YOUTUBE_API_KEY is set."""
        settings = get_settings()
        api_key = (settings.YOUTUBE_API_KEY or "").strip()
        if not api_key or not query:
            return None
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                res = await client.get(
                    f"{YOUTUBE_API_BASE}/search",
                    params={
                        "part": "snippet",
                        "q": query,
                        "type": "video",
                        "videoEmbeddable": "true",
                        "maxResults": 1,
                        "key": api_key,
                    },
                )
        except httpx.HTTPError:
            return None

        if res.status_code != 200:
            return None
        items = res.json().get("items") or []
        if not items:
            return None
        first = items[0]
        video_id = (first.get("id") or {}).get("videoId")
        if not video_id:
            return None
        title = (first.get("snippet") or {}).get("title")
        return f"https://www.youtube.com/watch?v={quote(str(video_id))}", (
            str(title).strip() if title else None
        )

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        site = args.site.strip().lower().replace(" ", "_")
        query = args.query.strip()
        custom_url = args.url.strip()
        settings = get_settings()

        target_url = ""
        label = "Open Link"
        resolved_title: str | None = None

        if site in {"youtube", "yt"}:
            if query:
                resolved = await self._resolve_top_youtube_video(query)
                if resolved:
                    target_url, resolved_title = resolved
                    label = "Play on YouTube"
                else:
                    target_url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
                    label = "Open YouTube Search"
            else:
                target_url = "https://www.youtube.com/"
                label = "Open YouTube"
        elif site in {"youtube_music", "yt_music"}:
            if query:
                target_url = f"https://music.youtube.com/search?q={quote_plus(query)}"
                label = "Open YouTube Music"
            else:
                target_url = "https://music.youtube.com/"
                label = "Open YouTube Music"
        elif site == "youtube_channel":
            cid = (settings.YOUTUBE_CHANNEL_ID or "").strip()
            target_url = f"https://www.youtube.com/channel/{quote(cid)}" if cid else "https://www.youtube.com/"
            label = "Open My YouTube Channel"
        elif site == "spotify":
            target_url = (
                f"https://open.spotify.com/search/{quote(query)}"
                if query
                else "https://open.spotify.com/"
            )
            label = "Open Spotify"
        elif site == "google":
            target_url = (
                f"https://www.google.com/search?q={quote_plus(query)}"
                if query
                else "https://www.google.com/"
            )
            label = "Open Google"
        elif site == "gmail":
            target_url = "https://mail.google.com/"
            label = "Open Gmail"
        elif site == "calendar":
            target_url = "https://calendar.google.com/"
            label = "Open Google Calendar"
        elif site == "github":
            target_url = "https://github.com/"
            label = "Open GitHub"
        elif site == "maps":
            target_url = (
                f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"
                if query
                else "https://maps.google.com/"
            )
            label = "Open Google Maps"
        elif site == "custom" and custom_url:
            target_url = custom_url
            label = "Open Website"
        elif custom_url:
            target_url = custom_url
            label = "Open Website"
        else:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Unsupported website target '{site}'. Specify a valid site or public https:// URL.",
                error_code="UNSUPPORTED_SITE",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if not _is_safe_public_https_url(target_url):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Blocked unsafe URL. Only public https:// destinations are allowed.",
                error_code="UNSAFE_URL",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        payload = {
            "action": "open_url",
            "label": label,
            "url": target_url,
            "title": resolved_title,
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
