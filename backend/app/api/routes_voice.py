"""ElevenLabs TTS Backend Proxy API Endpoints.

Keeps ELEVENLABS_API_KEY strictly on the server; browser never receives credentials.
"""

import base64
import binascii
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.auth import require_access_key
from app.core.config import get_settings
from app.providers.gemini_provider import GeminiProvider

logger = logging.getLogger("ambrose.api.voice")

router = APIRouter(
    prefix="/api/voice",
    tags=["Voice (TTS)"],
)

ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"


class TtsRequest(BaseModel):
    """Text-to-speech synthesis request payload."""

    text: str = Field(..., min_length=1, max_length=2000)


class SttRequest(BaseModel):
    """Speech-to-text transcription request payload (base64 encoded audio)."""

    audio_base64: str = Field(..., min_length=8, max_length=7_000_000)
    mime_type: str = Field(default="audio/webm", max_length=64)


ALLOWED_AUDIO_MIMES = (
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/wav",
    "audio/mpeg",
    "audio/x-wav",
)


@router.get("/status")
async def get_voice_status() -> dict[str, object]:
    """Return non-sensitive voice configuration readiness."""
    settings = get_settings()
    configured = bool(settings.ELEVENLABS_API_KEY and settings.ELEVENLABS_VOICE_ID)
    return {
        "enabled": settings.ELEVENLABS_ENABLED,
        "configured": configured,
        "model_id": settings.ELEVENLABS_MODEL_ID,
    }


@router.post("/tts", dependencies=[Depends(require_access_key)])
async def synthesize_speech(request: TtsRequest) -> Response:
    """Synthesize speech audio via ElevenLabs API proxy."""
    settings = get_settings()
    if not settings.ELEVENLABS_ENABLED:
        raise HTTPException(status_code=503, detail="ElevenLabs TTS is disabled by server config.")
    if not settings.ELEVENLABS_API_KEY or not settings.ELEVENLABS_VOICE_ID:
        raise HTTPException(
            status_code=503,
            detail="ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is not configured.",
        )

    url = f"{ELEVENLABS_API_BASE}/text-to-speech/{settings.ELEVENLABS_VOICE_ID}"
    try:
        async with httpx.AsyncClient(timeout=settings.ELEVENLABS_TIMEOUT_SECONDS) as client:
            res = await client.post(
                url,
                headers={
                    "xi-api-key": settings.ELEVENLABS_API_KEY,
                    "Content-Type": "application/json",
                },
                json={
                    "text": request.text.strip(),
                    "model_id": settings.ELEVENLABS_MODEL_ID,
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("ElevenLabs TTS network error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="ElevenLabs TTS connectivity failure.") from exc

    if res.status_code == 401:
        logger.warning("ElevenLabs TTS returned 401 (check key or text_to_speech permission).")
        raise HTTPException(
            status_code=502,
            detail="ElevenLabs rejected the key (ensure text_to_speech permission is enabled).",
        )
    if res.status_code == 429:
        raise HTTPException(status_code=429, detail="ElevenLabs quota or rate limit exceeded.")
    if res.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"ElevenLabs TTS returned HTTP {res.status_code}.",
        )

    return Response(content=res.content, media_type="audio/mpeg")


@router.post("/stt", dependencies=[Depends(require_access_key)])
async def transcribe_speech(request: SttRequest) -> dict[str, str]:
    """Transcribe recorded voice audio using Gemini backend proxy."""
    clean_mime = request.mime_type.split(";", 1)[0].strip().lower()
    if clean_mime not in ALLOWED_AUDIO_MIMES:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format: {clean_mime}")

    try:
        audio_bytes = base64.b64decode(request.audio_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid base64 audio payload.") from exc

    if len(audio_bytes) < 64 or len(audio_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio clip size out of allowed range.")

    provider = GeminiProvider()
    try:
        transcript = await provider.transcribe_audio(audio_bytes=audio_bytes, mime_type=clean_mime)
    except PermissionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("STT transcription failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Audio transcription failed.") from exc

    return {"transcript": transcript}
