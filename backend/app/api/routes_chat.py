"""Chat and Conversation Management API Endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.agent.ambrose import AmbroseAgent
from app.core.auth import require_access_key
from app.db.models import (
    delete_conversation,
    get_conversation,
    get_conversation_messages,
    list_conversations,
)
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(
    prefix="/api",
    tags=["Chat & Conversations"],
    dependencies=[Depends(require_access_key)],
)
agent = AmbroseAgent()


@router.post("/chat", response_model=ChatResponse)
async def post_chat_message(request: ChatRequest):
    """Dispatch a prompt to AMBROSE and receive a structured response."""
    return await agent.chat(request)


@router.get("/conversations")
async def get_conversations(limit: int = 50) -> list[dict[str, Any]]:
    """List recent conversation sessions."""
    return await list_conversations(limit=limit)


@router.get("/conversations/{conversation_id}")
async def get_conversation_history(conversation_id: str) -> dict[str, Any]:
    """Retrieve complete message thread for a conversation."""
    conversation = await get_conversation(conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    messages = await get_conversation_messages(conversation_id)
    return {
        "conversation": conversation,
        "messages": messages,
    }


@router.delete("/conversations/{conversation_id}")
async def remove_conversation(conversation_id: str) -> dict[str, bool]:
    """Delete a conversation session."""
    success = await delete_conversation(conversation_id)
    if not success:
        raise HTTPException(status_code=404, detail="Conversation not found or already removed.")
    return {"deleted": True}
