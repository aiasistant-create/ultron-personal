"""Model Router and Privacy Boundary Tests."""

from unittest.mock import AsyncMock, patch

import pytest

from app.core.security import SecurityViolation
from app.providers.router import ModelRouter, RoutingError
from app.schemas.chat import ProviderStatus


@pytest.mark.asyncio
async def test_router_defaults_to_local_ollama():
    """Verify router selects Ollama by default when available."""
    router = ModelRouter()
    mock_status = ProviderStatus(
        provider="ollama",
        is_available=True,
        is_configured=True,
        active_model="llama3.2:3b",
    )
    with patch.object(router.ollama, "get_status", new=AsyncMock(return_value=mock_status)):
        provider = await router.resolve_provider(
            requested_provider=None,
            user_message="Hello AMBROSE",
        )
        assert provider.name == "ollama"


@pytest.mark.asyncio
async def test_router_blocks_sensitive_data_to_cloud():
    """Verify router refuses to dispatch sensitive data to OpenAI."""
    router = ModelRouter()
    sensitive_msg = "Please analyze this token: sk-9876543210abcdef9876543210"

    with pytest.raises(SecurityViolation) as exc_info:
        await router.resolve_provider(
            requested_provider="openai",
            user_message=sensitive_msg,
        )
    assert "Sensitive data" in str(exc_info.value)


@pytest.mark.asyncio
async def test_router_never_silently_switches_without_consent():
    """Verify router raises clear error when local provider is offline and fallback is disabled."""
    router = ModelRouter()
    mock_status = ProviderStatus(
        provider="ollama",
        is_available=False,
        is_configured=True,
        error_detail="Connection refused",
    )
    with patch.object(router.ollama, "get_status", new=AsyncMock(return_value=mock_status)):
        with pytest.raises(RoutingError) as exc_info:
            await router.resolve_provider(
                requested_provider="ollama",
                user_message="Hello Sir",
                allow_cloud_fallback=False,
            )
        assert "Local provider 'ollama' is currently unavailable" in str(exc_info.value)
        assert "Cloud fallback is disabled by default" in str(exc_info.value)
