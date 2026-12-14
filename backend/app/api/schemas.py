"""Request models for the Maya API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    agent: str | None = Field(
        default=None,
        description="Force one agent: general, study, skill_map, job, weather, document, interview.",
    )
    document_id: str | None = None


class GoogleServiceRequest(BaseModel):
    service: str = Field(min_length=1, max_length=20, description="gmail or calendar")


class CalendarDraftRequest(BaseModel):
    message: str = Field(min_length=3, max_length=1000)
    conversation_id: str | None = None


class CalendarConfirmRequest(BaseModel):
    pending_id: str = Field(min_length=1, max_length=64)


class WeatherRequest(BaseModel):
    location: str = Field(min_length=1, max_length=80)


class McpToolsRequest(BaseModel):
    server: str


class McpCallRequest(BaseModel):
    server: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpAskRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    server: str | None = None


class WorkflowRequest(BaseModel):
    idea: str = Field(min_length=3, max_length=500)


class DesktopOpenApplicationRequest(BaseModel):
    app_name: str | None = Field(default=None, description="Application name to open.")
    application: str | None = Field(default=None, description="Alias for app_name.")
    name: str | None = Field(default=None, description="Alias for app_name.")
    app: str | None = Field(default=None, description="Alias for app_name.")


class DesktopOpenWebsiteRequest(BaseModel):
    url: str | None = Field(default=None, description="Website URL or name to open.")
    website: str | None = Field(default=None, description="Alias for url.")
    link: str | None = Field(default=None, description="Alias for url.")
