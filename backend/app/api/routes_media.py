"""Third-Party AI Image & Video Proxy API Endpoints."""

import logging
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.auth import require_access_key
from app.core.config import get_settings

logger = logging.getLogger("ambrose.api.media")

router = APIRouter(
    prefix="/api/media",
    tags=["Media Generation"],
)


class ImageGenProxyRequest(BaseModel):
    """Text-to-image proxy request payload (keyless Pollinations)."""

    prompt: str = Field(..., min_length=3, max_length=400)
    width: int = Field(default=1024, ge=256, le=1536)
    height: int = Field(default=1024, ge=256, le=1536)


class VideoGenRequest(BaseModel):
    """Text-to-video proxy request payload."""

    prompt: str = Field(..., min_length=3, max_length=300)
    duration: int = Field(default=4, ge=2, le=8)


@router.post("/image", dependencies=[Depends(require_access_key)])
async def generate_image_proxy(request: ImageGenProxyRequest) -> Response:
    """Proxy keyless Pollinations image bytes so Canvas video studio & downloads are CORS-clean."""
    encoded = quote(" ".join(request.prompt.strip().split()), safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}"
    try:
        async with httpx.AsyncClient(timeout=45.0, follow_redirects=True) as client:
            res = await client.get(
                url,
                params={
                    "width": request.width,
                    "height": request.height,
                    "nologo": "true",
                    "enhance": "true",
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("Pollinations image network error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Image generation service unreachable.") from exc

    if res.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Image generation returned HTTP {res.status_code}.",
        )

    media_type = res.headers.get("content-type") or "image/jpeg"
    return Response(content=res.content, media_type=media_type)


@router.post("/video", dependencies=[Depends(require_access_key)])
async def generate_video_proxy(request: VideoGenRequest) -> Response:
    """Proxy AI video generation to Pollinations API when POLLINATIONS_API_KEY is set."""
    settings = get_settings()
    api_key = (settings.POLLINATIONS_API_KEY or "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="POLLINATIONS_API_KEY is not configured on the server.",
        )

    encoded = quote(" ".join(request.prompt.strip().split()), safe="")
    url = f"https://gen.pollinations.ai/video/{encoded}"
    try:
        async with httpx.AsyncClient(timeout=90.0, follow_redirects=True) as client:
            res = await client.get(
                url,
                params={"model": "wan", "duration": request.duration},
                headers={"Authorization": f"Bearer {api_key}"},
            )
    except httpx.HTTPError as exc:
        logger.warning("Pollinations video network error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Video generation service unreachable.") from exc

    if res.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Video generation API returned HTTP {res.status_code}.",
        )

    media_type = res.headers.get("content-type") or "video/mp4"
    return Response(content=res.content, media_type=media_type)
