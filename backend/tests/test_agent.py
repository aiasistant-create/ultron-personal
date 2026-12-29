"""AMBROSE Central Agent and Chat Flow Tests."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.agent.ambrose import AmbroseAgent
from app.db.models import get_conversation_messages
from app.schemas.chat import ChatRequest


@pytest.mark.asyncio
async def test_ambrose_agent_chat_flow():
    """Verify AmbroseAgent orchestrates message persistence and response."""
    agent = AmbroseAgent()

    # Mock provider response
    mock_provider = AsyncMock()
    mock_provider.name = "ollama"
    mock_provider.generate_response = AsyncMock(
        return_value=("Certainly, Sir. I have calibrated the local systems.", "llama3.2:3b")
    )

    with patch.object(agent.router, "resolve_provider", new=AsyncMock(return_value=mock_provider)):
        req = ChatRequest(message="Run system diagnostics.")
        res = await agent.chat(req)

        assert res.conversation_id is not None
        assert "Certainly, Sir" in res.message
        assert res.provider_used == "ollama"
        assert res.model_used == "llama3.2:3b"

        # Verify messages stored in SQLite
        messages = await get_conversation_messages(res.conversation_id)
        assert len(messages) == 2
        assert messages[0]["sender"] == "user"
        assert messages[0]["content"] == "Run system diagnostics."
        assert messages[1]["sender"] == "assistant"
        assert "Certainly, Sir" in messages[1]["content"]


@pytest.mark.asyncio
async def test_chat_api_endpoint(async_client: AsyncClient):
    """Test full HTTP POST /api/chat endpoint."""
    with patch(
        "app.providers.ollama_provider.OllamaProvider.generate_response",
        new=AsyncMock(return_value=("Good day, Sir. All parameters nominal.", "llama3.2:3b")),
    ), patch(
        "app.providers.ollama_provider.OllamaProvider.get_status",
        new=AsyncMock(
            return_value=AsyncMock(is_available=True, is_configured=True, error_detail=None)
        ),
    ):
        payload = {"message": "Report status"}
        response = await async_client.post("/api/chat", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "Good day, Sir" in data["message"]
        assert data["provider_used"] == "ollama"
        assert "conversation_id" in data
