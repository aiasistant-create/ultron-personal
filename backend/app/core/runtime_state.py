"""AMBROSE Runtime State & Capability Awareness Subsystem.

Provides:
1. RuntimeContext: Pre-dispatch operational state and capability boundaries.
2. ResponseMetadata: Provenance tracking indicating origin and engine used.
3. OperationalIntent & RuntimeCapabilityService: Narrow intent detection and
   deterministic, truthful responses for operational and capability inquiries.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from app.core.config import Settings


class OperationalIntent(StrEnum):
    """Supported operational inquiry intents."""

    CLOUD_USAGE = "cloud_usage"
    ACTIVE_MODEL = "active_model"
    COMPUTER_ACCESS = "computer_access"
    MONITORING_STATUS = "monitoring_status"
    CURRENT_CAPABILITIES = "current_capabilities"
    SCHEDULE_AUTOMATION = "schedule_automation"
    SMART_HOME_IOT = "smart_home_iot"


@dataclass(frozen=True)
class RuntimeContext:
    """Snapshot of current system configuration, routing, and capabilities."""

    configured_default_provider: Literal["ollama", "openai"]
    configured_default_model: str
    request_provider: Literal["ollama", "openai"] | None
    request_model: str | None
    resolved_provider: Literal["ollama", "openai"]
    resolved_model: str
    cloud_enabled: bool
    key_configured: bool
    cloud_route_selected: bool
    cloud_in_use: bool = False
    computer_control_enabled: bool = False
    autonomous_monitoring: bool = False
    implemented_and_active_capabilities: list[str] = field(
        default_factory=lambda: [
            "Local LLM conversational inference via Ollama",
            "Conversation history persistence in SQLite",
            "Hardware environment diagnostics (GPU & VRAM telemetry)",
            "Model routing with local-first priority",
            "Privacy boundaries blocking credential dispatch to cloud",
        ]
    )
    implemented_but_disabled_capabilities: list[str] = field(
        default_factory=lambda: [
            "Cloud LLM integration (OpenAI gpt-4o-mini)",
        ]
    )
    not_yet_implemented_capabilities: list[str] = field(
        default_factory=lambda: [
            "Autonomous computer control & OS automation",
            "Background system and screen monitoring",
            "Automated calendar & task scheduling",
            "Smart home and IoT integrations",
        ]
    )


@dataclass(frozen=True)
class ResponseMetadata:
    """Provenance tracking for emitted responses."""

    response_origin: Literal[
        "deterministic_runtime_service",
        "llm_ollama",
        "llm_openai",
        "security_subsystem",
        "router",
    ]
    provider_used: str
    model_used: str
    cloud_in_use: bool = False


@dataclass(frozen=True)
class IntentMatch:
    """Result of operational intent detection."""

    intent: OperationalIntent
    matched_text: str


class RuntimeCapabilityService:
    """Deterministic runtime awareness and capability grounding service."""

    PATTERNS: dict[OperationalIntent, list[str]] = {
        OperationalIntent.CLOUD_USAGE: [
            r"^(?:are\s+you|do\s+you|is\s+ambrose)\s+(?:currently\s+|presently\s+)?(?:using|connected\s+to|relying\s+on|calling)\s+(?:any\s+)?cloud(?:\s+ai)?(?:\s+services?)?[\s\.\?\!\,\;]*$",
            r"^(?:do\s+you|are\s+you|is\s+ambrose)\s+(?:currently\s+|presently\s+)?(?:using|use)\s+(?:azure|google\s+cloud|openai|aws)(?:\s+or\s+(?:azure|google\s+cloud|openai|aws))?[\s\.\?\!\,\;]*$",
            r"^(?:is\s+cloud(?:\s+ai)?\s+(?:enabled|active|in\s+use|operational))[\s\.\?\!\,\;]*$",
            r"^(?:are\s+cloud\s+services\s+(?:active|enabled|in\s+use))[\s\.\?\!\,\;]*$",
        ],
        OperationalIntent.ACTIVE_MODEL: [
            r"^(?:which|what)\s+(?:ai\s+)?model\s+(?:is\s+(?:currently\s+)?(?:answering|running|active|powering|generating)(?:\s+(?:my\s+questions|responses?|this))?|are\s+you\s+(?:currently\s+)?(?:using|running))[\s\.\?\!\,\;]*$",
            r"^(?:what\s+is\s+the\s+(?:active|current)\s+(?:ai\s+)?model(?:\s+name)?)[\s\.\?\!\,\;]*$",
            r"^(?:which\s+model\s+am\s+i\s+talking\s+to)[\s\.\?\!\,\;]*$",
            r"^(?:what\s+model\s+are\s+you)[\s\.\?\!\,\;]*$",
        ],
        OperationalIntent.COMPUTER_ACCESS: [
            r"^(?:can\s+you|are\s+you\s+able\s+to|do\s+you)\s+(?:currently\s+|presently\s+)?(?:access|control|operate)\s+my\s+computer(?:\s+independently)?(?:\s+right\s+now)?[\s\.\?\!\,\;]*$",
            r"^(?:do\s+you\s+have\s+(?:independent\s+)?access\s+to\s+my\s+(?:computer|system|machine|pc))[\s\.\?\!\,\;]*$",
            r"^(?:can\s+you\s+control\s+my\s+(?:system|machine|pc))[\s\.\?\!\,\;]*$",
        ],
        OperationalIntent.MONITORING_STATUS: [
            r"^(?:are\s+you|is\s+ambrose)\s+(?:currently\s+|presently\s+)?monitoring\s+my\s+(?:system|computer|screen|activity)(?:\s+in\s+the\s+background)?[\s\.\?\!\,\;]*$",
            r"^(?:do\s+you\s+have\s+background\s+monitoring\s+(?:active|enabled))[\s\.\?\!\,\;]*$",
            r"^(?:are\s+you\s+watching\s+my\s+screen)[\s\.\?\!\,\;]*$",
        ],
        OperationalIntent.CURRENT_CAPABILITIES: [
            r"^(?:what\s+are\s+your\s+(?:current\s+)?capabilities|what\s+can\s+you\s+(?:currently\s+)?do|list\s+(?:your\s+)?(?:current\s+)?capabilities)[\s\.\?\!\,\;]*$",
            r"^(?:what\s+features\s+are\s+(?:currently\s+)?available)[\s\.\?\!\,\;]*$",
        ],
        OperationalIntent.SCHEDULE_AUTOMATION: [
            r"^(?:can\s+you\s+schedule|can\s+you\s+automate)\s+(?:(?:my\s+)?(?:tasks|meetings|emails|reminders))[\s\.\?\!\,\;]*$",
        ],
        OperationalIntent.SMART_HOME_IOT: [
            r"^(?:can\s+you|do\s+you)\s+control\s+(?:my\s+)?(?:lights|smart\s+home|thermostat|iot(?:\s+devices)?)[\s\.\?\!\,\;]*$",
        ],
    }

    def detect_intent(self, message: str) -> IntentMatch | None:
        """Evaluate whether a prompt is an operational inquiry."""
        normalized = " ".join(message.strip().split())
        if not normalized:
            return None

        for intent, patterns in self.PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, normalized, re.IGNORECASE):
                    return IntentMatch(intent=intent, matched_text=normalized)
        return None

    def generate_deterministic_response(
        self, intent: OperationalIntent, context: RuntimeContext
    ) -> tuple[str, ResponseMetadata]:
        """Produce a truthful, polite, deterministic response grounded in runtime state."""
        metadata = ResponseMetadata(
            response_origin="deterministic_runtime_service",
            provider_used="runtime_system",
            model_used="deterministic_policy",
            cloud_in_use=False,
        )

        match intent:
            case OperationalIntent.CLOUD_USAGE:
                if context.cloud_enabled:
                    text = (
                        f"No, Sir. Cloud inference was not used for this response; it was delivered locally "
                        f"by my deterministic runtime service. While cloud routing via {context.resolved_provider} "
                        f"is enabled in your system policy, this operational inquiry is handled strictly on local hardware."
                    )
                else:
                    cloud_status_note = (
                        "While an OpenAI API key is detected in the environment, cloud routing is disabled by policy."
                        if context.key_configured
                        else "No cloud API keys are configured, and cloud access is disabled by policy."
                    )
                    text = (
                        f"No, Sir. I am not currently using cloud AI services, including Azure, "
                        f"Google Cloud, or OpenAI. All inferences are executed locally on your "
                        f"machine via Ollama ({context.resolved_model}). {cloud_status_note}"
                    )

            case OperationalIntent.ACTIVE_MODEL:
                text = (
                    f"The primary configured intelligence engine for conversational responses is the local "
                    f"{context.resolved_model} model running on Ollama, Sir. However, this operational capability "
                    f"report is being delivered directly by my deterministic runtime service."
                )

            case OperationalIntent.COMPUTER_ACCESS:
                text = (
                    "No, Sir. Independent computer access and autonomous operating system control are not "
                    "implemented or enabled in this phase of AMBROSE. I operate strictly through direct "
                    "conversational interaction."
                )

            case OperationalIntent.MONITORING_STATUS:
                text = (
                    "No, Sir. Background system or screen monitoring is not active. I possess no background "
                    "surveillance or tracking capabilities in this phase."
                )

            case OperationalIntent.CURRENT_CAPABILITIES:
                active_list = "\n- ".join(context.implemented_and_active_capabilities)
                disabled_list = "\n- ".join(context.implemented_but_disabled_capabilities)
                future_list = "\n- ".join(context.not_yet_implemented_capabilities)
                text = (
                    f"Allow me to summarize my current operational status, Sir:\n\n"
                    f"Active Capabilities:\n- {active_list}\n\n"
                    f"Disabled Capabilities:\n- {disabled_list}\n\n"
                    f"Future / Unimplemented Capabilities:\n- {future_list}"
                )

            case OperationalIntent.SCHEDULE_AUTOMATION:
                text = (
                    "Task scheduling and calendar automation are not yet implemented in Phase 1, Sir. "
                    "Those autonomous capabilities are planned for upcoming development phases."
                )

            case OperationalIntent.SMART_HOME_IOT:
                text = (
                    "Smart home and IoT device controls are not currently supported, Sir. My operational scope "
                    "is currently focused on local conversation, hardware diagnostics, and secure agent orchestration."
                )

        return text, metadata


def build_runtime_context(
    settings: Settings,
    request_provider: Literal["ollama", "openai"] | None = None,
    request_model: str | None = None,
    resolved_provider: Literal["ollama", "openai"] | None = None,
    resolved_model: str | None = None,
    cloud_route_selected: bool | None = None,
    cloud_in_use: bool = False,
) -> RuntimeContext:
    """Build a RuntimeContext snapshot from settings, request, and routing resolution."""
    key_configured = bool(settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip())
    cloud_enabled = bool(settings.OPENAI_ENABLED and key_configured)

    final_resolved_provider = resolved_provider or request_provider or settings.DEFAULT_PROVIDER
    if final_resolved_provider == "openai" and not cloud_enabled:
        final_resolved_provider = "ollama"

    final_resolved_model = (
        resolved_model
        or request_model
        or (settings.OPENAI_MODEL if final_resolved_provider == "openai" else settings.OLLAMA_MODEL)
    )

    if cloud_route_selected is None:
        cloud_route_selected = (final_resolved_provider == "openai" and cloud_enabled)

    return RuntimeContext(
        configured_default_provider=settings.DEFAULT_PROVIDER,
        configured_default_model=(
            settings.OLLAMA_MODEL if settings.DEFAULT_PROVIDER == "ollama" else settings.OPENAI_MODEL
        ),
        request_provider=request_provider,
        request_model=request_model,
        resolved_provider=final_resolved_provider,
        resolved_model=final_resolved_model,
        cloud_enabled=cloud_enabled,
        key_configured=key_configured,
        cloud_route_selected=cloud_route_selected,
        cloud_in_use=cloud_in_use,
        computer_control_enabled=False,
        autonomous_monitoring=False,
    )
