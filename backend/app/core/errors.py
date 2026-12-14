"""Shared error types.

Every error carries a machine-readable ``kind`` and an HTTP status, so the API
can answer in a clear way and the UI can show a real reason. Messages never
contain credentials.
"""

from __future__ import annotations


class MayaError(Exception):
    """Base error for the application."""

    kind = "error"
    status_code = 500

    def __init__(
        self,
        message: str,
        *,
        kind: str | None = None,
        status_code: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if kind is not None:
            self.kind = kind
        if status_code is not None:
            self.status_code = status_code
        self.detail = detail or ""

    def as_dict(self) -> dict[str, str]:
        return {"error": self.message, "kind": self.kind}


class ConfigError(MayaError):
    """A required setting or key is missing."""

    kind = "config"
    status_code = 503


class LLMError(MayaError):
    """A model call failed."""

    kind = "llm"
    status_code = 502


class ToolError(MayaError):
    """An external tool or API call failed."""

    kind = "tool"
    status_code = 502


class AgentError(MayaError):
    """An agent could not produce an answer."""

    kind = "agent"
    status_code = 422


class RoutingError(MayaError):
    """The orchestrator could not select an agent."""

    kind = "routing"
    status_code = 422
