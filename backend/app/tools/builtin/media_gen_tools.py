"""Keyless AI Image Generator & Video Studio Tools (Pollinations + HF Spaces)."""

import json
import time
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.tools.base import BaseTool, RiskLevel, ToolResult

ASPECT_DIMENSIONS = {
    "square": (1024, 1024),
    "landscape": (1280, 720),
    "portrait": (1080, 1920),
}

HF_LTX_VIDEO_SPACE = "https://huggingface.co/spaces/Lightricks/ltx-video-distilled"


class ImageGenArgs(BaseModel):
    """Arguments for generating an AI image, thumbnail, logo, or wallpaper."""

    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=400,
        description="Detailed English visual description for the image to generate.",
    )
    aspect_ratio: Literal["square", "landscape", "portrait"] = Field(
        default="square",
        description="Use 'landscape' (1280x720) for YouTube thumbnails, 'portrait' (1080x1920) for Shorts/mobile, 'square' (1024x1024) otherwise.",
    )


class VideoGenArgs(BaseModel):
    """Arguments for generating an AI video or video production storyboard kit."""

    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=300,
        description="Detailed English scene/motion prompt for the video.",
    )
    duration_seconds: int = Field(
        default=4,
        ge=2,
        le=8,
        description="Requested clip length in seconds (2-8, default 4).",
    )


class GenerateImageTool(BaseTool):
    """Generate a live AI image inside chat using keyless Pollinations API."""

    name = "generate_image"
    description = (
        "Generate a real AI image, YouTube thumbnail, poster, logo, or wallpaper directly inside "
        "the ULTRON chat window (free, zero API key required)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = ImageGenArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        clean_prompt = " ".join(args.prompt.strip().split())
        width, height = ASPECT_DIMENSIONS[args.aspect_ratio]
        encoded = quote(clean_prompt, safe="")
        img_url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            f"?width={width}&height={height}&nologo=true&enhance=true"
        )
        payload = {
            "action": "show_image",
            "url": img_url,
            "prompt": clean_prompt,
            "width": width,
            "height": height,
            "label": "Open Full Image",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class GenerateVideoTool(BaseTool):
    """Generate an AI video (.mp4 when POLLINATIONS_API_KEY is set) or scene image + HF Space kit."""

    name = "generate_video"
    description = (
        "Create an AI video clip (if POLLINATIONS_API_KEY is set on server) OR generate an AI "
        "scene preview image plus a 1-click button to Hugging Face's free LTX-Video generator. "
        "Always also write a concise scene script when creating a video."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = VideoGenArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        clean_prompt = " ".join(args.prompt.strip().split())
        settings = get_settings()
        has_video_key = bool((settings.POLLINATIONS_API_KEY or "").strip())

        if has_video_key:
            payload = {
                "action": "generate_video",
                "prompt": clean_prompt,
                "duration": args.duration_seconds,
                "label": "Generate AI Video (.mp4)",
            }
        else:
            encoded = quote(clean_prompt, safe="")
            preview_url = (
                f"https://image.pollinations.ai/prompt/{encoded}"
                "?width=1280&height=720&nologo=true&enhance=true"
            )
            payload = {
                "action": "video_kit",
                "preview_image_url": preview_url,
                "space_url": HF_LTX_VIDEO_SPACE,
                "prompt": clean_prompt,
                "duration": args.duration_seconds,
                "note": (
                    "Video .mp4 rendering requires POLLINATIONS_API_KEY on server (or free "
                    "Hugging Face LTX-Video Space / local MoneyPrinterTurbo). Preview keyframe ready."
                ),
            }

        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )
