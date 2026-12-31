"""Third-Party AI Image, Gemini Vector Artwork & Video Proxy API Endpoints."""

import html
import logging
import re
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.auth import require_access_key
from app.core.config import get_settings
from app.providers.gemini_provider import GEMINI_API_BASE

logger = logging.getLogger("ambrose.api.media")

router = APIRouter(
    prefix="/api/media",
    tags=["Media Generation"],
)

_SVG_BLOCK_RE = re.compile(r"<svg\b[^>]*>.*", re.IGNORECASE | re.DOTALL)
_SVG_DANGEROUS_TAG_RE = re.compile(
    r"<\s*(script|foreignObject|iframe|object|embed|link|meta)\b[^>]*>.*?</\s*\1\s*>|<\s*(script|foreignObject|iframe|object|embed|link|meta)\b[^>]*/?>",
    re.IGNORECASE | re.DOTALL,
)
_SVG_EVENT_ATTR_RE = re.compile(r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_SVG_EXT_REF_RE = re.compile(r"""(href|xlink:href)\s*=\s*["']\s*(?:https?:|javascript:|data:text/html)[^"']*["']""", re.IGNORECASE)


def _sanitize_svg(raw_svg: str, width: int, height: int) -> str | None:
    """Extract and sanitize raw SVG markup so it renders safely in <img> and <canvas>."""
    match = _SVG_BLOCK_RE.search(raw_svg)
    if not match:
        return None
    svg = match.group(0)
    end_idx = svg.lower().find("</svg>")
    if end_idx != -1:
        svg = svg[: end_idx + 6]
    else:
        # Close truncated trailing partial tag safely if output stopped early
        last_gt = svg.rfind(">")
        if last_gt == -1:
            return None
        svg = svg[: last_gt + 1] + "</svg>"
    svg = _SVG_DANGEROUS_TAG_RE.sub("", svg)
    svg = _SVG_EVENT_ATTR_RE.sub("", svg)
    svg = _SVG_EXT_REF_RE.sub("", svg)

    # Guarantee explicit xmlns, width, height, and viewBox so Canvas drawImage never renders 0x0
    open_end = svg.find(">")
    if open_end == -1:
        return None
    open_tag = svg[: open_end + 1]
    body = svg[open_end + 1 :]
    if "xmlns=" not in open_tag:
        open_tag = open_tag.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    if "width=" not in open_tag:
        open_tag = open_tag.replace("<svg", f'<svg width="{width}"', 1)
    if "height=" not in open_tag:
        open_tag = open_tag.replace("<svg", f'<svg height="{height}"', 1)
    if "viewBox=" not in open_tag and "viewbox=" not in open_tag:
        open_tag = open_tag.replace("<svg", f'<svg viewBox="0 0 {width} {height}"', 1)
    return open_tag + body


def _build_procedural_svg(prompt: str, width: int, height: int) -> bytes:
    """Zero-dependency cinematic dark-red/space fallback SVG when external generators fail."""
    safe_title = html.escape(" ".join(prompt.split())[:54]) or "ULTRON Visual"
    low = prompt.lower()
    is_space = any(k in low for k in ("space", "galaxy", "star", "mars", "nebula", "planet", "cosmos"))
    c1, c2, c3 = ("#090314", "#3b0764", "#ef4444") if is_space else ("#140305", "#450a0a", "#dc2626")

    stars = []
    seed_val = sum(ord(ch) for ch in prompt) or 42
    for i in range(48):
        sx = ((seed_val * 37 + i * 193) % (width - 20)) + 10
        sy = ((seed_val * 53 + i * 127) % int(height * 0.72)) + 10
        sr = 1 + (i % 3) * 0.8
        op = 0.35 + (i % 5) * 0.13
        stars.append(f'<circle cx="{sx}" cy="{sy}" r="{sr:.1f}" fill="#f8fafc" opacity="{op:.2f}"/>')

    cx, cy = int(width * 0.52), int(height * 0.44)
    radius = int(min(width, height) * 0.22)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050204"/>
      <stop offset="55%" stop-color="{c1}"/>
      <stop offset="100%" stop-color="{c2}"/>
    </linearGradient>
    <radialGradient id="core" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#fecaca" stop-opacity="0.95"/>
      <stop offset="40%" stop-color="{c3}" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="{c3}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="{width}" height="{height}" fill="url(#bg)"/>
  {''.join(stars)}
  <circle cx="{cx}" cy="{cy}" r="{int(radius * 2.1)}" fill="url(#core)"/>
  <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="#f87171" stroke-width="3" opacity="0.75"/>
  <circle cx="{cx}" cy="{cy}" r="{int(radius * 0.65)}" fill="none" stroke="#fca5a5" stroke-width="1.5" stroke-dasharray="10 8" opacity="0.7"/>
  <path d="M0 {int(height*0.8)} Q {int(width*0.35)} {int(height*0.66)} {width} {int(height*0.78)} L {width} {height} L 0 {height} Z" fill="#070204" opacity="0.9"/>
  <text x="{int(width*0.5)}" y="{int(height*0.88)}" text-anchor="middle" fill="#fecaca" font-family="sans-serif" font-size="{max(18, int(height*0.036))}" font-weight="bold">{safe_title}</text>
</svg>'''
    return svg.encode("utf-8")


async def _try_gemini_image_or_svg(prompt: str, width: int, height: int) -> tuple[bytes, str] | None:
    """Use active Gemini API key for fast custom SVG vector artwork."""
    settings = get_settings()
    key = (settings.GEMINI_API_KEY or "").strip()
    if not key or not settings.GEMINI_ENABLED:
        return None

    text_model = settings.GEMINI_MODEL.removeprefix("models/")
    svg_instruction = (
        f'Generate ONLY valid compact raw <svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}"> vector artwork depicting: "{prompt}". '
        "Keep under 35 elements using rich linearGradient/radialGradient backgrounds, glowing highlights, "
        "and sharp geometric/scenic shapes. Do NOT include <script>, external URLs, <foreignObject>, or markdown fences."
    )
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            r = await client.post(
                f"{GEMINI_API_BASE}/models/{text_model}:generateContent",
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": svg_instruction}]}],
                    "generationConfig": {"temperature": 0.7, "maxOutputTokens": 4096},
                },
                timeout=18.0,
            )
            if r.status_code == 200:
                parts = ((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                raw = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                clean_svg = _sanitize_svg(raw, width, height)
                if clean_svg:
                    return clean_svg.encode("utf-8"), "image/svg+xml"
        except Exception as exc:
            logger.warning("Gemini SVG artwork fallback error: %s", type(exc).__name__)

    return None


class ImageGenProxyRequest(BaseModel):
    """Text-to-image generation request payload."""

    prompt: str = Field(..., min_length=3, max_length=400)
    width: int = Field(default=1024, ge=256, le=1536)
    height: int = Field(default=1024, ge=256, le=1536)


class VideoGenRequest(BaseModel):
    """Text-to-video proxy request payload."""

    prompt: str = Field(..., min_length=3, max_length=300)
    duration: int = Field(default=4, ge=2, le=8)


@router.post("/image", dependencies=[Depends(require_access_key)])
async def generate_image_proxy(request: ImageGenProxyRequest) -> Response:
    """Multi-tier image generator: keyed Pollinations -> keyless Pollinations -> Gemini SVG -> procedural SVG."""
    settings = get_settings()
    clean_prompt = " ".join(request.prompt.strip().split())
    encoded = quote(clean_prompt, safe="")
    pollinations_key = (settings.POLLINATIONS_API_KEY or "").strip()

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        # 1. Keyed Pollinations (highest quality if user configured key)
        if pollinations_key:
            try:
                res = await client.get(
                    f"https://gen.pollinations.ai/image/{encoded}",
                    params={"width": request.width, "height": request.height},
                    headers={"Authorization": f"Bearer {pollinations_key}"},
                )
                ctype = res.headers.get("content-type", "")
                if res.status_code == 200 and ctype.startswith("image/"):
                    return Response(content=res.content, media_type=ctype)
            except httpx.HTTPError as exc:
                logger.warning("Keyed Pollinations image error: %s", type(exc).__name__)

        # 2. Keyless Pollinations without paid 'enhance=true' flag
        try:
            res = await client.get(
                f"https://image.pollinations.ai/prompt/{encoded}",
                params={
                    "width": request.width,
                    "height": request.height,
                    "nologo": "true",
                },
                timeout=8.0,
            )
            ctype = res.headers.get("content-type", "")
            if res.status_code == 200 and ctype.startswith("image/"):
                return Response(content=res.content, media_type=ctype)
            logger.info("Keyless Pollinations returned HTTP %d; using Gemini artwork fallback", res.status_code)
        except httpx.HTTPError as exc:
            logger.info("Keyless Pollinations unreachable (%s); using Gemini artwork fallback", type(exc).__name__)

    # 3. Gemini native image / custom AI vector SVG artwork
    gemini_result = await _try_gemini_image_or_svg(clean_prompt, request.width, request.height)
    if gemini_result is not None:
        img_bytes, media_type = gemini_result
        return Response(content=img_bytes, media_type=media_type)

    # 4. Deterministic procedural SVG fallback (never throws 402/502)
    return Response(
        content=_build_procedural_svg(clean_prompt, request.width, request.height),
        media_type="image/svg+xml",
    )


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
