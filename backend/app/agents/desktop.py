"""Desktop Assistant: opens approved applications and websites."""

from __future__ import annotations

import re
from typing import Any

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.errors import ConfigError, LLMError, MayaError
from app.core.prompts import DESKTOP
from app.integrations import desktop as desktop_tools

_TOOLS = [
    {
        "name": "open_application",
        "description": "Open an approved application on the user's Windows computer.",
        "parameters": {
            "type": "object",
            "properties": {
                "app_name": {
                    "type": "string",
                    "description": "Application name, for example Notepad or VS Code.",
                }
            },
            "required": ["app_name"],
        },
    },
    {
        "name": "open_website",
        "description": "Open a website in the user's default browser.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "A website name, domain or http/https URL.",
                }
            },
            "required": ["url"],
        },
    },
]


class DesktopAgent(BaseAgent):
    agent_id = "desktop"
    label = "Desktop Assistant"
    description = "Opens approved applications and websites on this computer."

    def __init__(self, engine) -> None:
        super().__init__(engine)

    def handle(self, request: AgentRequest) -> AgentResult:
        if self.engine.configured():
            try:
                conversation = self.engine.chat_with_tools(
                    system=DESKTOP,
                    prompt=request.message,
                    tools=_TOOLS,
                    handler=self._handle_tool,
                )
                events = [
                    {
                        "tool": event.tool,
                        "arguments": event.arguments,
                        "ok": event.ok,
                        "result": event.result,
                    }
                    for event in conversation.tool_events
                ]
                answer = conversation.text.strip()
                if not answer and events:
                    answer = _answer_from_events(events)
                if not answer:
                    answer = "I could not complete that desktop action."
                return self._result(
                    self.agent_id,
                    answer,
                    metadata={"tool_events": events},
                )
            except (ConfigError, LLMError, MayaError):
                pass
            except Exception:  # fall back to deterministic handling
                pass

        return self._handle_deterministically(request.message)

    def _handle_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "open_application":
                return desktop_tools.open_application(str(arguments.get("app_name") or ""))
            if name == "open_website":
                return desktop_tools.open_website(str(arguments.get("url") or ""))
            return {"error": f"Unknown tool: {name}"}
        except MayaError as exc:
            return {"error": exc.message, "kind": exc.kind}

    def _handle_deterministically(self, message: str) -> AgentResult:
        text = (message or "").strip()
        target = re.sub(
            r"^(?:please\s+)?(?:open|launch|start|visit|go to)\s+",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip()
        if not target:
            target = text
        try:
            result = desktop_tools.open_target(target)
            answer = str(result.get("output") or result.get("reason") or f"Opened {target}.")
            return self._result(self.agent_id, answer, metadata={"result": result})
        except MayaError as exc:
            return self._result(
                self.agent_id,
                exc.message,
                metadata={"error_kind": exc.kind},
            )


def _answer_from_events(events: list[dict[str, Any]]) -> str:
    for event in events:
        result = event.get("result")
        if isinstance(result, dict):
            if result.get("status") == "opened":
                if "url" in result:
                    return f"Opened {result['url']} in your default browser."
                if "app_name" in result:
                    return f"Opened {result['app_name']}."
            if result.get("error"):
                return str(result["error"])
    return ""
