"""Maya FastAPI application."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import (
    routes_calendar,
    routes_chat,
    routes_desktop,
    routes_documents,
    routes_gmail,
    routes_google,
    routes_system,
    routes_tools,
    routes_workflows,
)
from app.core.config import get_settings
from app.core.errors import MayaError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("maya")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    logger.info(
        "Maya ready: model=%s data=%s",
        settings.gemini_model,
        settings.resolved_data_dir,
    )
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Maya — Personal AI Assistant",
        description=(
            "A multi-agent Generative AI assistant: LLM engine, specialised agents, "
            "an orchestrator, RAG, MCP tools and a CrewAI workflow."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for module in (
        routes_system,
        routes_calendar,
        routes_chat,
        routes_desktop,
        routes_documents,
        routes_gmail,
        routes_google,
        routes_tools,
        routes_workflows,
    ):
        app.include_router(module.router)
    app.include_router(routes_google.alias_router)

    @app.exception_handler(MayaError)
    async def maya_error_handler(request: Request, exc: MayaError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.message, "kind": exc.kind},
        )

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {"name": "Maya Personal AI Assistant", "docs": "/docs", "health": "/api/health"}

    return app


app = create_app()
