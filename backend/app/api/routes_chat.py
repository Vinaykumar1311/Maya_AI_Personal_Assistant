"""Chat and conversation routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.schemas import ChatRequest
from app.deps import get_services

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat")
def chat(body: ChatRequest) -> dict:
    """Route one message to the best agent and return its answer."""
    services = get_services()
    metadata = {"document_id": body.document_id} if body.document_id else {}
    return services.service.chat(
        body.message,
        conversation_id=body.conversation_id,
        forced_agent=body.agent,
        metadata=metadata,
    )


@router.get("/conversations")
def list_conversations() -> dict:
    return {"conversations": get_services().db.list_conversations()}


@router.post("/conversations")
def create_conversation() -> dict:
    return get_services().db.create_conversation()


@router.get("/conversations/{conversation_id}/messages")
def get_messages(conversation_id: str, limit: int = 100) -> dict:
    services = get_services()
    if services.db.get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {
        "conversation_id": conversation_id,
        "messages": services.db.get_messages(conversation_id, limit=max(1, min(limit, 200))),
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str) -> dict:
    services = get_services()
    if not services.db.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"status": "deleted", "conversation_id": conversation_id}
