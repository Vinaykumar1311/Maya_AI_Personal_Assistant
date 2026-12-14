"""Health, settings and agent discovery."""

from __future__ import annotations

from fastapi import APIRouter

from app import __version__
from app.deps import get_services

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@router.get("/agents")
def agents() -> dict[str, list[dict]]:
    return {"agents": get_services().service.agent_infos()}


@router.get("/settings")
def settings() -> dict:
    services = get_services()
    crewai_ready, crewai_reason = services.workflow.available()
    return {
        "providers": services.settings.provider_status(),
        "llm": services.engine.status(),
        "agents": services.service.agent_infos(),
        "features": {
            "document_rag": True,
            "weather": services.weather.configured(),
            "job_search": services.search.configured(),
            "mcp_servers": len(services.mcp.status()),
            "crewai_workflow": crewai_ready,
            "crewai_reason": crewai_reason,
        },
        "document_ai": {
            "embedding_model": services.settings.embedding_model,
            "chunk_size": services.settings.chunk_size,
            "chunk_overlap": services.settings.chunk_overlap,
            "retrieval_k": services.settings.retrieval_k,
        },
    }
