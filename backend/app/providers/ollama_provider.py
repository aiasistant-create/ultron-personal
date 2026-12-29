"""Ollama Local AI Provider Interface.

Connects to the local Ollama daemon (127.0.0.1:11434).
Keeps all inference strictly local for high privacy and zero data leakage.
"""

import logging
import time
from collections.abc import AsyncGenerator

import httpx

from app.core.config import get_settings
from app.providers.base import LLMProvider
from app.schemas.chat import ChatMessage, ProviderStatus

logger = logging.getLogger("ambrose.providers.ollama")


class OllamaProvider(LLMProvider):
    """Local Ollama Provider adapter."""

    def __init__(self):
        self.settings = get_settings()
        self.base_url = self.settings.OLLAMA_BASE_URL.rstrip("/")
        self.timeout = self.settings.OLLAMA_TIMEOUT_SECONDS

    @property
    def name(self) -> str:
        return "ollama"

    async def get_status(self) -> ProviderStatus:
        """Check if local Ollama daemon is active and list installed models."""
        start_time = time.perf_counter()
        active_model = self.settings.OLLAMA_MODEL
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{self.base_url}/api/tags")
                latency = round((time.perf_counter() - start_time) * 1000, 2)

                if res.status_code == 200:
                    data = res.json()
                    models = [m.get("name", "") for m in data.get("models", [])]
                    return ProviderStatus(
                        provider="ollama",
                        is_available=True,
                        is_configured=True,
                        active_model=active_model,
                        available_models=models,
                        latency_ms=latency,
                        error_detail=None,
                    )
                else:
                    return ProviderStatus(
                        provider="ollama",
                        is_available=False,
                        is_configured=True,
                        active_model=active_model,
                        latency_ms=latency,
                        error_detail=f"Ollama returned HTTP {res.status_code}",
                    )
        except Exception as exc:
            return ProviderStatus(
                provider="ollama",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                error_detail=f"Cannot reach local Ollama daemon at {self.base_url}: {exc}",
            )

    async def generate_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> tuple[str, str]:
        """Generate response via Ollama /api/chat."""
        selected_model = model or self.settings.OLLAMA_MODEL
        payload_messages = [{"role": m.role, "content": m.content} for m in messages]

        payload = {
            "model": selected_model,
            "messages": payload_messages,
            "stream": False,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(f"{self.base_url}/api/chat", json=payload)

                if res.status_code == 200:
                    data = res.json()
                    content = data.get("message", {}).get("content", "")
                    return content, selected_model

                if res.status_code == 404 or "not found" in res.text.lower():
                    # Check available models
                    tags_res = await client.get(f"{self.base_url}/api/tags")
                    available = []
                    if tags_res.status_code == 200:
                        available = [m.get("name") for m in tags_res.json().get("models", [])]

                    avail_str = ", ".join(available) if available else "no models currently downloaded"
                    msg = (
                        f"I apologize, Sir, but the local model '{selected_model}' has not been pulled yet. "
                        f"Currently available local models: [{avail_str}]. "
                        f"To download this model onto your RTX 4050, please run `ollama run {selected_model}` in PowerShell."
                    )
                    return msg, selected_model

                raise RuntimeError(f"Ollama error (HTTP {res.status_code}): {res.text}")

        except httpx.ConnectError as exc:
            logger.error("Failed to connect to Ollama at %s: %s", self.base_url, exc)
            raise ConnectionError(
                f"Local intelligence provider (Ollama) is offline at {self.base_url}. "
                "Please ensure Ollama is launched, Sir."
            ) from exc
        except httpx.TimeoutException as exc:
            logger.error("Ollama request timed out after %s seconds", self.timeout)
            raise TimeoutError(
                f"Local intelligence provider timed out after {self.timeout}s."
            ) from exc

    async def stream_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream response chunks from Ollama."""
        selected_model = model or self.settings.OLLAMA_MODEL
        payload_messages = [{"role": m.role, "content": m.content} for m in messages]
        payload = {
            "model": selected_model,
            "messages": payload_messages,
            "stream": True,
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
                if response.status_code != 200:
                    yield f"Error from Ollama (HTTP {response.status_code})"
                    return
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        import json
                        chunk = json.loads(line)
                        content = chunk.get("message", {}).get("content", "")
                        if content:
                            yield content
                    except Exception:
                        continue
