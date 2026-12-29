"""OpenAI Cloud AI Provider Interface.

Integrates with OpenAI API / OpenAI Agents SDK.
Credentials are kept strictly in backend environment variables.
Cloud usage is opt-in and restricted according to security policies.
"""

import logging
import time
from collections.abc import AsyncGenerator

from openai import APIError, AsyncOpenAI, AuthenticationError

from app.core.config import get_settings
from app.providers.base import LLMProvider
from app.schemas.chat import ChatMessage, ProviderStatus

logger = logging.getLogger("ambrose.providers.openai")


class OpenAIProvider(LLMProvider):
    """OpenAI Cloud Provider Adapter."""

    def __init__(self):
        self.settings = get_settings()

    @property
    def name(self) -> str:
        return "openai"

    def _get_client(self) -> AsyncOpenAI | None:
        key = self.settings.OPENAI_API_KEY
        if not key or not self.settings.OPENAI_ENABLED:
            return None
        return AsyncOpenAI(api_key=key, timeout=self.settings.OPENAI_TIMEOUT_SECONDS)

    async def get_status(self) -> ProviderStatus:
        """Probe OpenAI API connectivity if configured."""
        active_model = self.settings.OPENAI_MODEL
        if not self.settings.OPENAI_API_KEY:
            return ProviderStatus(
                provider="openai",
                is_available=False,
                is_configured=False,
                active_model=active_model,
                available_models=[],
                error_detail="OPENAI_API_KEY not configured in environment.",
            )

        if not self.settings.OPENAI_ENABLED:
            return ProviderStatus(
                provider="openai",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                available_models=[],
                error_detail="Cloud provider is disabled by policy (OPENAI_ENABLED=false).",
            )

        client = self._get_client()
        if not client:
            return ProviderStatus(
                provider="openai",
                is_available=False,
                is_configured=False,
                active_model=active_model,
                error_detail="OpenAI client could not be initialized.",
            )

        start_time = time.perf_counter()
        try:
            # Lightweight probe
            models_res = await client.models.list()
            latency = round((time.perf_counter() - start_time) * 1000, 2)
            model_ids = [m.id for m in models_res.data if "gpt" in m.id][:10]
            return ProviderStatus(
                provider="openai",
                is_available=True,
                is_configured=True,
                active_model=active_model,
                available_models=model_ids,
                latency_ms=latency,
                error_detail=None,
            )
        except AuthenticationError:
            return ProviderStatus(
                provider="openai",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                error_detail="Invalid OpenAI API key credentials.",
            )
        except Exception as exc:
            return ProviderStatus(
                provider="openai",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                error_detail=f"OpenAI connectivity error: {exc}",
            )

    async def generate_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> tuple[str, str]:
        """Generate response via OpenAI Chat Completions / Agents SDK."""
        client = self._get_client()
        if not client:
            raise PermissionError(
                "OpenAI Cloud provider is not enabled or credentials are missing. "
                "Cloud access requires explicit configuration."
            )

        selected_model = model or self.settings.OPENAI_MODEL
        payload_messages = [{"role": m.role, "content": m.content} for m in messages]

        try:
            response = await client.chat.completions.create(
                model=selected_model,
                messages=payload_messages,
                temperature=0.7,
            )
            content = response.choices[0].message.content or ""
            return content, selected_model
        except AuthenticationError as exc:
            logger.error("OpenAI authentication error: %s", exc)
            raise PermissionError("OpenAI authentication failed. Please verify credentials.") from exc
        except APIError as exc:
            logger.error("OpenAI API error: %s", exc)
            raise RuntimeError(f"OpenAI service error: {exc.message}") from exc

    async def stream_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream tokens sequentially from OpenAI."""
        client = self._get_client()
        if not client:
            yield "OpenAI provider is not configured or disabled."
            return

        selected_model = model or self.settings.OPENAI_MODEL
        payload_messages = [{"role": m.role, "content": m.content} for m in messages]

        stream = await client.chat.completions.create(
            model=selected_model,
            messages=payload_messages,
            stream=True,
        )
        async for chunk in stream:
            token = chunk.choices[0].delta.content
            if token:
                yield token
