"""Multi-agent workflow route."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from app.api.schemas import WorkflowRequest
from app.deps import get_services

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


@router.get("/game/status")
def game_status() -> dict:
    ready, reason = get_services().workflow.available()
    return {"available": ready, "reason": reason}


@router.post("/game")
async def run_game_workflow(body: WorkflowRequest) -> dict:
    """Run Designer -> Developer -> QA in CrewAI. This takes a minute or two."""
    services = get_services()
    return await asyncio.to_thread(services.workflow.run, body.idea)
