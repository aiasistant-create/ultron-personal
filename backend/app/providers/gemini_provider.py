"""Google Gemini Cloud AI Provider Interface.

Integrates with Google AI Studio (generativelanguage.googleapis.com/v1beta)
using httpx so credentials remain strictly on the backend environment.
"""

import asyncio
import base64
import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from app.core.config import get_settings
from app.providers.base import LLMProvider
from app.schemas.chat import ChatAction, ChatMessage, ProviderStatus
from app.tools.base import ToolCall
from app.tools.dispatcher import ToolDispatcher, TurnExecutionTracker
from app.tools.registry import ToolRegistry

logger = logging.getLogger("ambrose.providers.gemini")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_FALLBACK_MODELS = ("gemini-3-flash-preview", "gemini-3.1-flash-lite-preview")


def _sanitize_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip JSON Schema keys not accepted by Gemini functionDeclarations."""
    allowed = {"type", "description", "enum", "properties", "required", "items", "minimum", "maximum"}
    cleaned: dict[str, Any] = {}
    for k, v in schema.items():
        if k not in allowed:
            continue
        if k == "properties" and isinstance(v, dict):
            cleaned[k] = {
                pk: _sanitize_gemini_schema(pv) for pk, pv in v.items() if isinstance(pv, dict)
            }
        elif k == "items" and isinstance(v, dict):
            cleaned[k] = _sanitize_gemini_schema(v)
        elif k == "type" and isinstance(v, str):
            cleaned[k] = v.upper()
        else:
            cleaned[k] = v
    return cleaned


def _format_gemini_declarations(registry: ToolRegistry) -> list[dict[str, Any]]:
    """Convert AMBROSE ToolRegistry schemas into Gemini functionDeclarations."""
    declarations: list[dict[str, Any]] = []
    for tool in registry.list_tools():
        params = _sanitize_gemini_schema(tool.args_schema.model_json_schema())
        decl: dict[str, Any] = {
            "name": tool.name,
            "description": tool.description,
        }
        if params.get("properties"):
            decl["parameters"] = params
        declarations.append(decl)
    return declarations


def _format_gemini_payload(messages: list[ChatMessage]) -> dict[str, Any]:
    """Convert normalized ChatMessage list into Gemini generateContent payload."""
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []

    for msg in messages:
        if msg.role == "system":
            if msg.content.strip():
                system_parts.append(msg.content.strip())
            continue
        role = "model" if msg.role == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": msg.content}]})

    if not contents:
        contents.append({"role": "user", "parts": [{"text": "Hello"}]})

    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "temperature": 0.7,
        },
    }
    if system_parts:
        payload["system_instruction"] = {
            "parts": [{"text": "\n\n".join(system_parts)}],
        }
    return payload


class GeminiProvider(LLMProvider):
    """Google Gemini Cloud Provider Adapter."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def name(self) -> str:
        return "gemini"

    def _redact(self, text: str) -> str:
        key = self.settings.GEMINI_API_KEY
        if key:
            return text.replace(key, "[REDACTED]")
        return text

    async def _post_generate_with_retry(
        self,
        client: httpx.AsyncClient,
        key: str,
        selected_model: str,
        payload: dict[str, Any],
    ) -> tuple[httpx.Response, str]:
        """Post generateContent with fast fallback retry on timeout or transient HTTP errors."""
        candidates = [selected_model]
        for fb in GEMINI_FALLBACK_MODELS:
            if fb not in candidates:
                candidates.append(fb)

        per_attempt_timeout = min(float(self.settings.GEMINI_TIMEOUT_SECONDS), 16.0)
        last_res: httpx.Response | None = None
        last_exc: httpx.TimeoutException | None = None
        used_model = selected_model

        for idx, model_name in enumerate(candidates):
            url = f"{GEMINI_API_BASE}/models/{model_name}:generateContent"
            try:
                res = await client.post(
                    url,
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=per_attempt_timeout,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                if idx == len(candidates) - 1:
                    raise
                logger.warning(
                    "Gemini timeout after %.1fs on %s; failing over to %s",
                    per_attempt_timeout,
                    model_name,
                    candidates[idx + 1],
                )
                continue

            last_res = res
            used_model = model_name
            if res.status_code not in (429, 502, 503, 504) or idx == len(candidates) - 1:
                break
            logger.warning(
                "Gemini HTTP %d on %s; failing over to %s",
                res.status_code,
                model_name,
                candidates[idx + 1],
            )
            await asyncio.sleep(0.4)

        if last_res is None:
            assert last_exc is not None
            raise last_exc
        return last_res, used_model

    async def get_status(self) -> ProviderStatus:
        """Probe Gemini API connectivity without leaking credentials."""
        active_model = self.settings.GEMINI_MODEL
        key = self.settings.GEMINI_API_KEY
        if not key:
            return ProviderStatus(
                provider="gemini",
                is_available=False,
                is_configured=False,
                active_model=active_model,
                available_models=[],
                error_detail="GEMINI_API_KEY not configured in environment.",
            )

        if not self.settings.GEMINI_ENABLED:
            return ProviderStatus(
                provider="gemini",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                available_models=[],
                error_detail="Cloud provider is disabled by policy (GEMINI_ENABLED=false).",
            )

        start_time = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(
                    f"{GEMINI_API_BASE}/models",
                    headers={"x-goog-api-key": key},
                )
            latency = round((time.perf_counter() - start_time) * 1000, 2)
            if res.status_code != 200:
                return ProviderStatus(
                    provider="gemini",
                    is_available=False,
                    is_configured=True,
                    active_model=active_model,
                    latency_ms=latency,
                    error_detail=f"Gemini API returned HTTP {res.status_code}.",
                )
            models_raw = res.json().get("models", [])
            model_ids = [
                m.get("name", "").removeprefix("models/")
                for m in models_raw
                if "generateContent" in (m.get("supportedGenerationMethods") or [])
            ]
            featured = [
                m for m in model_ids if "gemini-3.5-flash" in m or "gemini-flash-latest" in m or "gemini-3" in m
            ][:10]
            return ProviderStatus(
                provider="gemini",
                is_available=True,
                is_configured=True,
                active_model=active_model,
                available_models=featured or model_ids[:10],
                latency_ms=latency,
                error_detail=None,
            )
        except Exception as exc:
            logger.warning("Gemini status check failed: %s", type(exc).__name__)
            return ProviderStatus(
                provider="gemini",
                is_available=False,
                is_configured=True,
                active_model=active_model,
                error_detail=f"Gemini connectivity error: {type(exc).__name__}",
            )

    async def generate_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> tuple[str, str]:
        """Generate response via Google Gemini generateContent REST API."""
        key = self.settings.GEMINI_API_KEY
        if not key or not self.settings.GEMINI_ENABLED:
            raise PermissionError(
                "Gemini Cloud provider is not enabled or credentials are missing."
            )

        selected_model = (model or self.settings.GEMINI_MODEL).removeprefix("models/")
        payload = _format_gemini_payload(messages)

        try:
            async with httpx.AsyncClient(timeout=self.settings.GEMINI_TIMEOUT_SECONDS) as client:
                res, selected_model = await self._post_generate_with_retry(
                    client, key, selected_model, payload
                )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Gemini request timed out.") from exc
        except httpx.HTTPError as exc:
            logger.error("Gemini HTTP error: %s", type(exc).__name__)
            raise RuntimeError(f"Gemini connectivity error: {type(exc).__name__}") from exc

        if res.status_code in (401, 403):
            logger.error("Gemini auth failure: HTTP %d", res.status_code)
            raise PermissionError("Gemini authentication failed. Please verify GEMINI_API_KEY.")
        if res.status_code == 429:
            raise RuntimeError("Gemini rate limit or free quota exceeded. Please try again shortly.")
        if res.status_code != 200:
            err_msg = self._redact(res.text[:240])
            logger.error("Gemini API error HTTP %d: %s", res.status_code, err_msg)
            raise RuntimeError(f"Gemini API returned HTTP {res.status_code}.")

        data = res.json()
        candidates = data.get("candidates") or []
        if not candidates:
            block_reason = (data.get("promptFeedback") or {}).get("blockReason")
            if block_reason:
                raise RuntimeError(f"Gemini declined the request ({block_reason}).")
            return "", selected_model

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        return text, selected_model

    async def generate_with_tools(
        self,
        messages: list[ChatMessage],
        registry: ToolRegistry,
        dispatcher: ToolDispatcher,
        model: str | None = None,
    ) -> tuple[str, str, list[str], list[ChatAction]]:
        """Generate response with Gemini native function calling through ToolDispatcher.

        Enforces AMBROSE's TurnExecutionTracker limits (max 3 rounds, max 3 tool calls).
        Returns (response_text, model_used, tools_used_names, client_actions).
        """
        key = self.settings.GEMINI_API_KEY
        if not key or not self.settings.GEMINI_ENABLED:
            raise PermissionError(
                "Gemini Cloud provider is not enabled or credentials are missing."
            )

        selected_model = (model or self.settings.GEMINI_MODEL).removeprefix("models/")
        actual_model = selected_model

        base_payload = _format_gemini_payload(messages)
        contents: list[dict[str, Any]] = list(base_payload["contents"])
        declarations = _format_gemini_declarations(registry)
        tracker = TurnExecutionTracker()
        tools_used: list[str] = []
        actions: list[ChatAction] = []

        async with httpx.AsyncClient(timeout=self.settings.GEMINI_TIMEOUT_SECONDS) as client:
            for round_idx in range(tracker.max_rounds + 1):
                req_payload: dict[str, Any] = {
                    "contents": contents,
                    "generationConfig": base_payload["generationConfig"],
                }
                if "system_instruction" in base_payload:
                    req_payload["system_instruction"] = base_payload["system_instruction"]
                if declarations and round_idx < tracker.max_rounds:
                    req_payload["tools"] = [{"functionDeclarations": declarations}]

                try:
                    res, actual_model = await self._post_generate_with_retry(
                        client, key, actual_model, req_payload
                    )
                except httpx.TimeoutException as exc:
                    raise RuntimeError("Gemini request timed out.") from exc
                except httpx.HTTPError as exc:
                    logger.error("Gemini HTTP error: %s", type(exc).__name__)
                    raise RuntimeError(f"Gemini connectivity error: {type(exc).__name__}") from exc

                if res.status_code in (401, 403):
                    raise PermissionError("Gemini authentication failed. Please verify GEMINI_API_KEY.")
                if res.status_code == 429:
                    raise RuntimeError("Gemini rate limit or free quota exceeded. Please try again shortly.")
                if res.status_code != 200:
                    logger.error(
                        "Gemini API error HTTP %d: %s",
                        res.status_code,
                        self._redact(res.text[:240]),
                    )
                    raise RuntimeError(f"Gemini API returned HTTP {res.status_code}.")

                data = res.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    return "", actual_model, tools_used, actions

                model_content = candidates[0].get("content") or {}
                parts = model_content.get("parts") or []
                fn_calls = [p["functionCall"] for p in parts if isinstance(p, dict) and "functionCall" in p]

                if not fn_calls:
                    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                    return text, actual_model, tools_used, actions

                # Append exact model turn (preserves Gemini thoughtSignature if present!)
                contents.append(model_content)

                fn_responses: list[dict[str, Any]] = []
                for fc in fn_calls:
                    tool_name = str(fc.get("name", ""))
                    tool_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                    call_id = str(fc.get("id") or f"gemini-{uuid.uuid4().hex[:10]}")
                    result = await dispatcher.dispatch(
                        ToolCall(
                            call_id=call_id,
                            name=tool_name,
                            arguments=tool_args,
                            provider="gemini",
                        ),
                        tracker=tracker,
                    )
                    tools_used.append(tool_name)
                    try:
                        parsed_out = json.loads(result.output) if result.success else {"error": result.output, "code": result.error_code}
                    except json.JSONDecodeError:
                        parsed_out = {"result": result.output} if result.success else {"error": result.output}
                    if result.success and isinstance(parsed_out, dict):
                        act_type = parsed_out.get("action")
                        if (
                            act_type == "open_url"
                            and isinstance(parsed_out.get("url"), str)
                            and parsed_out["url"].startswith("https://")
                        ):
                            actions.append(
                                ChatAction(
                                    type="open_url",
                                    label=str(parsed_out.get("label") or "Open Link"),
                                    url=parsed_out["url"],
                                )
                            )
                        elif act_type == "media_control" and isinstance(
                            parsed_out.get("command"), str
                        ):
                            actions.append(
                                ChatAction(
                                    type="media_control",
                                    label=str(parsed_out.get("label") or "Media Control"),
                                    command=parsed_out["command"],
                                    steps=parsed_out.get("steps"),
                                )
                            )
                        elif act_type == "launch_app" and isinstance(
                            parsed_out.get("app_name"), str
                        ):
                            actions.append(
                                ChatAction(
                                    type="launch_app",
                                    label=str(parsed_out.get("label") or "Launch App"),
                                    app_name=parsed_out["app_name"],
                                )
                            )
                        elif act_type == "install_app" and isinstance(
                            parsed_out.get("package_key"), str
                        ):
                            actions.append(
                                ChatAction(
                                    type="install_app",
                                    label=str(parsed_out.get("label") or "Confirm Install"),
                                    package_key=parsed_out["package_key"],
                                    requires_confirmation=True,
                                )
                            )
                        elif act_type == "store_search" and isinstance(
                            parsed_out.get("query"), str
                        ):
                            actions.append(
                                ChatAction(
                                    type="store_search",
                                    label=str(parsed_out.get("label") or "Search Microsoft Store"),
                                    query=parsed_out["query"],
                                    requires_confirmation=True,
                                )
                            )
                    fn_responses.append(
                        {
                            "functionResponse": {
                                "name": tool_name,
                                "response": parsed_out,
                            }
                        }
                    )

                contents.append({"role": "user", "parts": fn_responses})
                if round_idx + 1 < tracker.max_rounds:
                    tracker.advance_round()

        return "Tool round limit reached before finalizing a reply.", actual_model, tools_used, actions

    async def transcribe_audio(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
    ) -> str:
        """Transcribe short spoken audio via Gemini multimodal input."""
        key = self.settings.GEMINI_API_KEY
        if not key or not self.settings.GEMINI_ENABLED:
            raise PermissionError("Gemini provider is not enabled or credentials are missing.")

        selected_model = self.settings.GEMINI_MODEL.removeprefix("models/")
        b64_audio = base64.b64encode(audio_bytes).decode("ascii")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Transcribe the exact spoken words from this audio clip "
                                "(supports English, Hindi, or Hinglish). Return ONLY the transcript text. "
                                "If the audio contains only silence or noise with no speech, reply with EXACTLY: [SILENCE]"
                            )
                        },
                        {"inlineData": {"mimeType": mime_type, "data": b64_audio}},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.0},
        }

        async with httpx.AsyncClient(timeout=self.settings.GEMINI_TIMEOUT_SECONDS) as client:
            res, _ = await self._post_generate_with_retry(client, key, selected_model, payload)

        if res.status_code != 200:
            logger.error("Gemini STT error HTTP %d: %s", res.status_code, self._redact(res.text[:200]))
            raise RuntimeError(f"Speech transcription returned HTTP {res.status_code}.")

        candidates = res.json().get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if text.upper() == "[SILENCE]" or text == "":
            return ""
        return text

    async def stream_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield generated response (non-streaming fallback adapter)."""
        content, _ = await self.generate_response(messages=messages, model=model)
        yield content
