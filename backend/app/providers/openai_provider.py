"""OpenAI & OpenAI-Compatible Cloud AI Provider Interface.

Supports official OpenAI AND free OpenAI-compatible gateways (Groq, OpenRouter,
GitHub Models, NVIDIA NIM, LLM7.io) via OPENAI_BASE_URL.
Credentials are kept strictly in backend environment variables.
"""

import json
import logging
import time
from collections.abc import AsyncGenerator
from typing import Any

from openai import APIError, AsyncOpenAI, AuthenticationError

from app.core.config import get_settings
from app.providers.action_helper import collect_client_action
from app.providers.base import LLMProvider
from app.schemas.chat import ChatAction, ChatMessage, ProviderStatus
from app.tools.base import ToolCall
from app.tools.dispatcher import ToolDispatcher, TurnExecutionTracker
from app.tools.registry import ToolRegistry

logger = logging.getLogger("ambrose.providers.openai")


def _format_openai_tools(registry: ToolRegistry) -> list[dict[str, Any]]:
    """Convert AMBROSE ToolRegistry schemas into OpenAI tool definitions."""
    tools: list[dict[str, Any]] = []
    for tool in registry.list_tools():
        schema = dict(tool.args_schema.model_json_schema())
        schema.pop("title", None)
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": schema,
                },
            }
        )
    return tools


class OpenAIProvider(LLMProvider):
    """OpenAI and OpenAI-Compatible Cloud Provider Adapter."""

    def __init__(self):
        self.settings = get_settings()

    @property
    def name(self) -> str:
        return "openai"

    def _get_client(self) -> AsyncOpenAI | None:
        key = self.settings.OPENAI_API_KEY
        if not key or not self.settings.OPENAI_ENABLED:
            return None
        kwargs: dict[str, Any] = {
            "api_key": key,
            "timeout": self.settings.OPENAI_TIMEOUT_SECONDS,
        }
        base_url = (self.settings.OPENAI_BASE_URL or "").strip()
        if base_url:
            kwargs["base_url"] = base_url.rstrip("/")
        return AsyncOpenAI(**kwargs)

    async def get_status(self) -> ProviderStatus:
        """Probe OpenAI-compatible API connectivity if configured."""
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
        is_custom_gateway = bool((self.settings.OPENAI_BASE_URL or "").strip())
        try:
            models_res = await client.models.list()
            latency = round((time.perf_counter() - start_time) * 1000, 2)
            all_ids = [m.id for m in models_res.data]
            model_ids = (
                all_ids[:15]
                if is_custom_gateway
                else [m for m in all_ids if "gpt" in m][:10] or all_ids[:10]
            )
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
                error_detail="Invalid OpenAI / gateway API key credentials.",
            )
        except APIError as exc:
            # Some OpenAI-compatible gateways omit GET /models while supporting /chat/completions
            if is_custom_gateway and getattr(exc, "status_code", None) in (404, 405):
                latency = round((time.perf_counter() - start_time) * 1000, 2)
                return ProviderStatus(
                    provider="openai",
                    is_available=True,
                    is_configured=True,
                    active_model=active_model,
                    available_models=[active_model],
                    latency_ms=latency,
                    error_detail=None,
                )
            return ProviderStatus(
                provider="openai",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                error_detail=f"OpenAI connectivity error: {exc}",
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
        """Generate response via OpenAI-compatible Chat Completions API."""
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

    async def generate_with_tools(
        self,
        messages: list[ChatMessage],
        registry: ToolRegistry,
        dispatcher: ToolDispatcher,
        model: str | None = None,
    ) -> tuple[str, str, list[str], list[ChatAction]]:
        """Generate response with OpenAI-compatible tool calling through ToolDispatcher."""
        client = self._get_client()
        if not client:
            raise PermissionError(
                "OpenAI Cloud provider is not enabled or credentials are missing."
            )

        selected_model = model or self.settings.OPENAI_MODEL
        chat_messages: list[dict[str, Any]] = [
            {"role": m.role, "content": m.content} for m in messages
        ]
        tool_defs = _format_openai_tools(registry)
        tracker = TurnExecutionTracker()
        tools_used: list[str] = []
        actions: list[ChatAction] = []

        for round_idx in range(tracker.max_rounds + 1):
            kwargs: dict[str, Any] = {
                "model": selected_model,
                "messages": chat_messages,
                "temperature": 0.7,
            }
            if tool_defs and round_idx < tracker.max_rounds:
                kwargs["tools"] = tool_defs

            try:
                response = await client.chat.completions.create(**kwargs)
            except AuthenticationError as exc:
                raise PermissionError("OpenAI authentication failed. Please verify credentials.") from exc
            except APIError as exc:
                # Some lightweight free gateway models reject function-calling parameters;
                # fall back seamlessly to standard chat completions on round 0.
                if round_idx == 0 and getattr(exc, "status_code", None) in (400, 422):
                    logger.info(
                        "Model %s does not accept tool schemas (%s); falling back to plain chat.",
                        selected_model,
                        exc.status_code,
                    )
                    text, used_model = await self.generate_response(messages=messages, model=model)
                    return text, used_model, [], []
                logger.error("OpenAI API error: %s", exc)
                raise RuntimeError(f"OpenAI service error: {exc.message}") from exc

            choice = response.choices[0].message
            tool_calls = getattr(choice, "tool_calls", None) or []
            if not tool_calls:
                return (choice.content or "").strip(), selected_model, tools_used, actions

            chat_messages.append(
                {
                    "role": "assistant",
                    "content": choice.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments or "{}",
                            },
                        }
                        for tc in tool_calls
                    ],
                }
            )

            for tc in tool_calls:
                tool_name = str(tc.function.name or "")
                try:
                    tool_args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(tool_args, dict):
                        tool_args = {}
                except json.JSONDecodeError:
                    tool_args = {}

                result = await dispatcher.dispatch(
                    ToolCall(
                        call_id=str(tc.id),
                        name=tool_name,
                        arguments=tool_args,
                        provider="openai",
                    ),
                    tracker=tracker,
                )
                tools_used.append(tool_name)
                try:
                    parsed_out = (
                        json.loads(result.output)
                        if result.success
                        else {"error": result.output, "code": result.error_code}
                    )
                except json.JSONDecodeError:
                    parsed_out = (
                        {"result": result.output} if result.success else {"error": result.output}
                    )
                collect_client_action(result, parsed_out, actions)
                chat_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(tc.id),
                        "content": json.dumps(parsed_out, ensure_ascii=False),
                    }
                )

            if round_idx + 1 < tracker.max_rounds:
                tracker.advance_round()

        return "Tool round limit reached before finalizing a reply.", selected_model, tools_used, actions

    async def stream_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream tokens sequentially from OpenAI-compatible provider."""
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
