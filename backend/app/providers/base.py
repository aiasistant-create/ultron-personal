"""Base Abstract Class for AI Model Providers."""

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator

from app.schemas.chat import ChatMessage, ProviderStatus


class LLMProvider(ABC):
    """Abstract interface defining required provider behaviors."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier (e.g. 'ollama', 'openai')."""
        ...

    @abstractmethod
    async def get_status(self) -> ProviderStatus:
        """Probe provider connectivity, available models, and latency."""
        ...

    @abstractmethod
    async def generate_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> tuple[str, str]:
        """Generate a response given conversation messages.

        Returns a tuple: (response_text, model_name_used).
        """
        ...

    @abstractmethod
    async def stream_response(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream response tokens sequentially."""
        ...
