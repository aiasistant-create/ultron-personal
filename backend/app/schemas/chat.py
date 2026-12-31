"""Pydantic Request and Response Data Transfer Objects for AMBROSE."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


class ChatMessage(BaseModel):
    """Normalized chat message structure."""

    role: Literal["user", "assistant", "system"]
    content: str
    timestamp: datetime = Field(default_factory=utc_now)
    provider: str | None = None
    model: str | None = None


class ChatRequest(BaseModel):
    """Payload sent by client when issuing a prompt to AMBROSE."""

    message: str = Field(..., min_length=1, description="User instruction or message")
    conversation_id: str | None = Field(default=None, description="Existing conversation UUID")
    provider: Literal["ollama", "openai", "gemini"] | None = Field(
        default=None,
        description="Explicit provider override. Defaults to system configuration.",
    )
    model: str | None = Field(default=None, description="Model identifier override")
    allow_cloud_fallback: bool | None = Field(
        default=None,
        description="Explicit consent for cloud fallback if local provider fails.",
    )
    memory_enabled: bool = Field(
        default=True,
        description="Whether to include saved long-term memory facts in context.",
    )
    user_name: str | None = Field(
        default=None,
        max_length=64,
        description="Optional preferred owner name/title for personalization.",
    )


class ChatAction(BaseModel):
    """Structured safe client-side UI action (URL, media, apps, files, memory/tasks, system)."""

    type: Literal[
        "open_url",
        "media_control",
        "launch_app",
        "install_app",
        "store_search",
        "save_memory",
        "add_task",
        "complete_task",
        "create_file",
        "system_action",
        "show_image",
        "generate_video",
        "video_studio",
        "send_email",
    ]
    label: str
    url: str | None = None
    command: str | None = None
    steps: int | None = None
    app_name: str | None = None
    package_key: str | None = None
    query: str | None = None
    key: str | None = None
    value: str | None = None
    title: str | None = None
    task_id: str | None = None
    filename: str | None = None
    content: str | None = None
    open_after_create: bool = True
    sys_action: str | None = None
    text: str | None = None
    prompt: str | None = None
    width: int | None = None
    height: int | None = None
    duration: int | None = None
    scene_prompts: list[str] = Field(default_factory=list)
    scene_captions: list[str] = Field(default_factory=list)
    to_email: str | None = None
    subject: str | None = None
    body: str | None = None
    requires_confirmation: bool = False


class ChatResponse(BaseModel):
    """Payload returned by AMBROSE to the client."""

    conversation_id: str
    message: str
    provider_used: str
    model_used: str
    response_time_ms: float
    tools_used: list[str] = Field(default_factory=list)
    actions: list[ChatAction] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=utc_now)


class ProviderStatus(BaseModel):
    """Live connectivity and readiness status for an AI provider."""

    provider: str
    is_available: bool
    is_configured: bool
    active_model: str | None = None
    available_models: list[str] = Field(default_factory=list)
    latency_ms: float | None = None
    error_detail: str | None = None


class RecommendedModel(BaseModel):
    """Recommended local model tailored to detected hardware."""

    name: str
    parameters: str
    vram_required_mb: int
    description: str
    fits_vram: bool


class HardwareInfo(BaseModel):
    """Detected hardware details and recommendations."""

    gpu_name: str | None = None
    vram_total_mb: int | None = None
    vram_free_mb: int | None = None
    driver_version: str | None = None
    recommended_models: list[RecommendedModel] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """System health check and environmental status."""

    status: str = "operational"
    app_name: str
    version: str
    greeting: str
    tagline: str
    default_provider: str
    cloud_fallback_enabled: bool
    providers: dict[str, ProviderStatus]
    hardware: HardwareInfo
