"""Shared agent interface.

Every specialist implements the same contract, so the orchestrator can call any
agent without knowing its internals. Agents receive the shared LLM engine and
never build their own clients.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.llm import LLMEngine, LLMResponse


@dataclass
class AgentRequest:
    """One user turn handed to an agent."""

    message: str
    conversation_id: str = ""
    history: list[dict[str, str]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentResult:
    """One agent answer with its sources and detail."""

    agent: str
    answer: str
    sources: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    provider: str = ""
    model: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "answer": self.answer,
            "sources": self.sources,
            "metadata": self.metadata,
            "provider": self.provider,
            "model": self.model,
        }


class BaseAgent:
    """Base class for every specialist agent."""

    agent_id: str = "base"
    label: str = "Base agent"
    description: str = ""

    def __init__(self, engine: LLMEngine) -> None:
        self.engine = engine

    # -- availability ---------------------------------------------------
    def available(self) -> tuple[bool, str]:
        """Return (ready, reason). A false result must explain what is missing."""
        if not self.engine.configured():
            return False, "GEMINI_API_KEY is not configured."
        return True, ""

    # -- work -----------------------------------------------------------
    def handle(self, request: AgentRequest) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError

    def info(self) -> dict[str, Any]:
        ready, reason = self.available()
        return {
            "id": self.agent_id,
            "label": self.label,
            "description": self.description,
            "available": ready,
            "reason": reason,
        }

    # -- helpers --------------------------------------------------------
    def generate(
        self,
        *,
        system: str,
        prompt: str,
        history: list[dict[str, str]] | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        messages = _history_messages(history, limit=6)
        return self.engine.generate(
            system=system,
            prompt=prompt,
            messages=messages,
            temperature=temperature,
        )

    @staticmethod
    def _result(
        agent_id: str,
        answer: str,
        response: LLMResponse | None = None,
        sources: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AgentResult:
        return AgentResult(
            agent=agent_id,
            answer=answer,
            sources=sources or [],
            metadata=metadata or {},
            provider=response.provider if response else "",
            model=response.model if response else "",
        )


def _history_messages(
    history: list[dict[str, str]] | None,
    *,
    limit: int,
) -> list[dict[str, str]]:
    """Keep the last few turns and drop anything that is not user/assistant."""
    cleaned: list[dict[str, str]] = []
    for item in history or []:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            cleaned.append({"role": role, "content": content})
    return cleaned[-limit:]
