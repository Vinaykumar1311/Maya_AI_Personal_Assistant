"""Test doubles for the LLM layer."""

from __future__ import annotations

from typing import Any, Callable

from app.core.llm import LLMResponse, ToolConversation, ToolEvent


class FakeEngine:
    """Deterministic stand-in for LLMEngine.

    ``json_replies`` is a list returned in order, so an interview can be tested
    turn by turn. When the list is empty the default reply is used.
    """

    def __init__(
        self,
        *,
        text: str = "Fake answer.",
        json_replies: list[dict[str, Any]] | None = None,
        json_reply: dict[str, Any] | None = None,
        is_configured: bool = True,
        raise_json: Exception | None = None,
        tool_text: str = "Fake tool answer.",
    ) -> None:
        self.text_reply = text
        self.json_replies = list(json_replies or [])
        self.default_json = json_reply or {"agent": "general", "confidence": 0.5, "reason": "fake"}
        self.is_configured = is_configured
        self.raise_json = raise_json
        self.tool_text = tool_text
        self.calls: list[dict[str, Any]] = []

    def configured(self) -> bool:
        return self.is_configured

    def status(self) -> list[dict[str, Any]]:
        return [{"provider": "fake", "model": "fake", "configured": self.is_configured, "role": "primary"}]

    def generate(
        self,
        *,
        system: str,
        prompt: str | None = None,
        messages: list[dict[str, str]] | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.calls.append({"system": system, "prompt": prompt, "json_mode": json_mode})
        return LLMResponse(
            text=self.text_reply,
            provider="fake",
            model="fake-model",
            input_tokens=1,
            output_tokens=1,
        )

    def text(self, *, system: str, prompt: str, temperature: float | None = None) -> str:
        return self.generate(system=system, prompt=prompt, temperature=temperature).text

    def json(self, *, system: str, prompt: str, temperature: float = 0.1) -> dict[str, Any]:
        self.calls.append({"system": system, "prompt": prompt, "json_mode": True})
        if self.raise_json is not None:
            raise self.raise_json
        if self.json_replies:
            return self.json_replies.pop(0)
        return dict(self.default_json)

    def chat_with_tools(
        self,
        *,
        system: str,
        prompt: str,
        tools: list[dict[str, Any]],
        handler: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_rounds: int = 4,
    ) -> ToolConversation:
        first = tools[0]["name"] if tools else "none"
        result = handler(first, {}) if tools else {}
        return ToolConversation(
            text=self.tool_text,
            provider="fake",
            model="fake-model",
            tool_events=[ToolEvent(tool=first, arguments={}, ok=True, result=result)],
        )
