"""Easy-Mode YouTube Data API v3 Tool (Read-Only, API Key — No OAuth Required)."""

import json
import time

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.tools.base import BaseTool, RiskLevel, ToolResult

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


class YouTubeStatsArgs(BaseModel):
    """Arguments for fetching YouTube channel stats and latest videos."""

    model_config = ConfigDict(extra="forbid")

    max_videos: int = Field(
        default=5,
        ge=1,
        le=10,
        description="Number of recent videos to fetch (1-10).",
    )


class GetYouTubeChannelStatsTool(BaseTool):
    """Fetch public YouTube channel statistics and recent video uploads."""

    name = "get_youtube_channel_stats"
    description = (
        "Fetch YouTube channel subscriber count, total views, video count, and recent uploads "
        "using YOUTUBE_API_KEY and YOUTUBE_CHANNEL_ID from server env (no OAuth needed)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = YouTubeStatsArgs
    timeout_seconds = 5.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        settings = get_settings()
        api_key = (settings.YOUTUBE_API_KEY or "").strip()
        channel_id = (settings.YOUTUBE_CHANNEL_ID or "").strip()

        if not api_key or not channel_id:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=(
                    "YouTube integration is not configured yet. To enable easy mode (no OAuth), "
                    "add YOUTUBE_API_KEY and YOUTUBE_CHANNEL_ID to backend/.env."
                ),
                error_code="NOT_CONFIGURED",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        try:
            async with httpx.AsyncClient(timeout=4.5) as client:
                ch_res = await client.get(
                    f"{YOUTUBE_API_BASE}/channels",
                    params={
                        "part": "snippet,statistics",
                        "id": channel_id,
                        "key": api_key,
                    },
                )
                if ch_res.status_code != 200:
                    return ToolResult(
                        tool_name=self.name,
                        call_id=call_id,
                        success=False,
                        output=f"YouTube API returned HTTP {ch_res.status_code}.",
                        error_code="UPSTREAM_ERROR",
                        execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
                    )
                items = ch_res.json().get("items") or []
                if not items:
                    return ToolResult(
                        tool_name=self.name,
                        call_id=call_id,
                        success=False,
                        output="YouTube channel not found. Check YOUTUBE_CHANNEL_ID.",
                        error_code="NOT_FOUND",
                        execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
                    )

                vid_res = await client.get(
                    f"{YOUTUBE_API_BASE}/search",
                    params={
                        "part": "snippet",
                        "channelId": channel_id,
                        "order": "date",
                        "type": "video",
                        "maxResults": args.max_videos,
                        "key": api_key,
                    },
                )
                videos = []
                if vid_res.status_code == 200:
                    for item in vid_res.json().get("items") or []:
                        snippet = item.get("snippet") or {}
                        videos.append(
                            {
                                "title": snippet.get("title"),
                                "published_at": snippet.get("publishedAt"),
                                "video_id": (item.get("id") or {}).get("videoId"),
                            }
                        )

            channel = items[0]
            stats = channel.get("statistics") or {}
            snippet = channel.get("snippet") or {}
            payload = {
                "channel_title": snippet.get("title"),
                "subscribers": stats.get("subscriberCount"),
                "total_views": stats.get("viewCount"),
                "video_count": stats.get("videoCount"),
                "recent_videos": videos,
            }
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=True,
                output=json.dumps(payload, ensure_ascii=False),
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"YouTube API connectivity error ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
