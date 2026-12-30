"""AMBROSE Central Agent Service.

Coordinates conversation memory, personality grounding, routing, and provider execution.
Enforces the mandatory 7-stage processing pipeline with sensitive-input protection:
1. Normalize incoming user input.
2. Evaluate sensitive-data policy and target provider.
3. Determine whether the request must be blocked.
4. Perform operational intent detection only after security validation.
5. Generate a deterministic response or perform permitted local inference.
6. Persist conversation data using sanitized content (raw credentials never stored).
7. Return accurate response provenance.
"""

import logging
import time

from app.core.config import get_settings
from app.core.personality import get_ambrose_system_prompt
from app.core.runtime_state import RuntimeCapabilityService, build_runtime_context
from app.core.security import (
    SecurityViolation,
    contains_sensitive_data,
    sanitize_sensitive_content,
)
from app.db.models import (
    create_conversation,
    get_conversation,
    get_conversation_messages,
    list_memories,
    save_message,
)
from app.providers.gemini_provider import GeminiProvider
from app.providers.openai_provider import OpenAIProvider
from app.providers.router import ModelRouter, RoutingError
from app.schemas.chat import ChatAction, ChatMessage, ChatRequest, ChatResponse
from app.tools.builtin import build_default_tool_registry
from app.tools.dispatcher import ToolDispatcher

logger = logging.getLogger("ambrose.agent")


class AmbroseAgent:
    """Central AMBROSE Agent Service."""

    def __init__(self):
        self.settings = get_settings()
        self.router = ModelRouter()
        self.capability_service = RuntimeCapabilityService()
        self.tool_registry = build_default_tool_registry()
        self.tool_dispatcher = ToolDispatcher(self.tool_registry)

    async def _persist_conversation(
        self,
        conversation_id: str | None,
        sanitized_title: str,
        sanitized_user_message: str,
        assistant_message: str,
        provider_used: str,
        model_used: str,
    ) -> str:
        """Helper to establish conversation and persist sanitized messages."""
        # Sanitize assistant response, provider metadata, and error details before writing to SQLite
        sanitized_assistant_message = sanitize_sensitive_content(assistant_message)
        sanitized_provider = sanitize_sensitive_content(provider_used)
        sanitized_model = sanitize_sensitive_content(model_used)

        # Ensure conversation title is clean of raw credentials
        safe_title = sanitize_sensitive_content(sanitized_title)
        if contains_sensitive_data(safe_title):
            safe_title = "[Confidential Operation]"

        if not conversation_id:
            resolved_id = await create_conversation(title=safe_title)
        else:
            existing = await get_conversation(conversation_id)
            if not existing:
                await create_conversation(title=safe_title, conversation_id=conversation_id)
            resolved_id = conversation_id

        await save_message(
            conversation_id=resolved_id,
            sender="user",
            content=sanitized_user_message,
        )
        await save_message(
            conversation_id=resolved_id,
            sender="assistant",
            content=sanitized_assistant_message,
            provider_used=sanitized_provider,
            model_used=sanitized_model,
        )
        return resolved_id

    async def chat(self, request: ChatRequest) -> ChatResponse:
        """Process incoming user prompt through AMBROSE architecture."""
        start_time = time.perf_counter()

        # Step 1: Normalize input
        normalized_message = " ".join(request.message.strip().split())

        # Step 2: Evaluate sensitive-data policy and target provider
        target_provider = request.provider or self.settings.DEFAULT_PROVIDER
        is_sensitive = contains_sensitive_data(normalized_message)

        # Prepare sanitized user message and safe title for storage
        if is_sensitive:
            sanitized_user_message = sanitize_sensitive_content(normalized_message)
            raw_title = sanitize_sensitive_content(normalized_message[:40])
            sanitized_title = (
                "[Confidential Operation]" if contains_sensitive_data(raw_title) else raw_title
            )
        else:
            sanitized_user_message = normalized_message
            sanitized_title = normalized_message[:40]

        # Step 3: Determine whether the request must be blocked
        if is_sensitive and target_provider in ("openai", "gemini"):
            logger.warning("Privacy violation blocked: Sensitive data cannot be dispatched to cloud provider.")
            sec_err_msg = (
                "Sensitive data or credentials detected. By privacy policy, this prompt "
                "cannot be dispatched to cloud providers. Please use local Ollama."
            )
            response_text = f"I must decline that action, Sir. {sec_err_msg}"
            provider_used = "security_subsystem"
            model_used = "security_policy"

            # Step 6: Persist conversation data using sanitized content
            conversation_id = await self._persist_conversation(
                conversation_id=request.conversation_id,
                sanitized_title=sanitized_title,
                sanitized_user_message=sanitized_user_message,
                assistant_message=response_text,
                provider_used=provider_used,
                model_used=model_used,
            )

            # Step 7: Return accurate response provenance
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            return ChatResponse(
                conversation_id=conversation_id,
                message=response_text,
                provider_used=provider_used,
                model_used=model_used,
                response_time_ms=elapsed_ms,
            )

        # Step 4: Perform operational intent detection only after security validation
        intent_match = self.capability_service.detect_intent(normalized_message)
        tools_used: list[str] = []
        actions: list[ChatAction] = []

        # Step 5: Generate deterministic response or perform permitted local inference
        if intent_match:
            runtime_context = build_runtime_context(
                settings=self.settings,
                request_provider=request.provider,
                request_model=request.model,
                cloud_route_selected=False,
                cloud_in_use=False,
            )
            response_text, meta = self.capability_service.generate_deterministic_response(
                intent=intent_match.intent,
                context=runtime_context,
            )
            provider_used = meta.provider_used
            model_used = meta.model_used

        else:
            # Permitted conversational inference flow (local-first or cloud if permitted)
            try:
                router_result = await self.router.resolve(
                    requested_provider=request.provider,
                    user_message=normalized_message,
                    allow_cloud_fallback=request.allow_cloud_fallback,
                )
                provider = router_result.provider
                provider_name = router_result.provider_name
                target_model = request.model or router_result.model_name
                cloud_in_use = provider_name in ("openai", "gemini")

                # Build grounded runtime context for prompt injection
                runtime_context = build_runtime_context(
                    settings=self.settings,
                    request_provider=request.provider,
                    request_model=request.model,
                    resolved_provider=provider_name,
                    resolved_model=target_model,
                    cloud_route_selected=cloud_in_use,
                    cloud_in_use=cloud_in_use,
                )

                # Retrieve historical context from SQLite (if existing conversation)
                history_rows = []
                if request.conversation_id:
                    history_rows = await get_conversation_messages(
                        conversation_id=request.conversation_id,
                        limit=self.settings.MAX_HISTORY_MESSAGES,
                    )

                # Construct message chain with AMBROSE system personality grounded in runtime state
                system_prompt = get_ambrose_system_prompt(runtime_context)

                # Append optional long-term user memory facts (sanitized, non-sensitive)
                if request.memory_enabled:
                    memory_lines: list[str] = []
                    if request.user_name and request.user_name.strip():
                        memory_lines.append(
                            f"- preferred_name: {sanitize_sensitive_content(request.user_name.strip())}"
                        )
                    saved_memories = await list_memories()
                    for mem in saved_memories[:20]:
                        safe_val = sanitize_sensitive_content(str(mem.get("value", "")))
                        if not contains_sensitive_data(safe_val):
                            memory_lines.append(f"- {mem.get('key')}: {safe_val}")
                    if memory_lines:
                        system_prompt += (
                            "\n\nKnown personal context (user-approved long-term memory):\n"
                            + "\n".join(memory_lines)
                        )

                messages: list[ChatMessage] = [
                    ChatMessage(role="system", content=system_prompt)
                ]

                for row in history_rows:
                    role = "user" if row["sender"] == "user" else "assistant"
                    messages.append(ChatMessage(role=role, content=row["content"]))

                # For permitted local execution, append the current prompt in-memory
                messages.append(ChatMessage(role="user", content=normalized_message))

                # Execute generation (Gemini & OpenAI-compatible providers support read-only tool calling)
                if isinstance(provider, (GeminiProvider, OpenAIProvider)):
                    response_text, model_used, tools_used, actions = await provider.generate_with_tools(
                        messages=messages,
                        registry=self.tool_registry,
                        dispatcher=self.tool_dispatcher,
                        model=request.model,
                    )
                else:
                    response_text, model_used = await provider.generate_response(
                        messages=messages,
                        model=request.model,
                    )
                provider_used = provider.name

            except SecurityViolation as sec_err:
                response_text = f"I must decline that action, Sir. {sec_err}"
                provider_used = "security_subsystem"
                model_used = "security_policy"

            except RoutingError as route_err:
                response_text = f"Routing notice, Sir: {route_err}"
                provider_used = "router"
                model_used = "policy_engine"

            except Exception as exc:
                logger.exception("Unexpected error during agent processing: %s", exc)
                response_text = (
                    f"I apologize, Sir, but an unexpected error occurred while communicating with the intelligence engine: {exc}"
                )
                provider_used = request.provider or self.settings.DEFAULT_PROVIDER
                model_used = "unknown"

        # Step 6: Persist conversation data using sanitized content
        conversation_id = await self._persist_conversation(
            conversation_id=request.conversation_id,
            sanitized_title=sanitized_title,
            sanitized_user_message=sanitized_user_message,
            assistant_message=response_text,
            provider_used=provider_used,
            model_used=model_used,
        )

        # Step 7: Return accurate response provenance
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)

        return ChatResponse(
            conversation_id=conversation_id,
            message=response_text,
            provider_used=provider_used,
            model_used=model_used,
            response_time_ms=elapsed_ms,
            tools_used=tools_used,
            actions=actions,
        )
