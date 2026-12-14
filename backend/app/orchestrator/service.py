"""Chat service: validation, conversation state and response assembly."""

from __future__ import annotations

import logging
import time
from typing import Any

from app.agents.base import AgentResult
from app.core.config import Settings
from app.core.errors import MayaError
from app.orchestrator.graph import MayaGraph
from app.orchestrator.router import IntentRouter
from app.storage.db import Database

logger = logging.getLogger(__name__)


class ChatService:
    """One entry point for a user turn."""

    def __init__(
        self,
        *,
        db: Database,
        router: IntentRouter,
        agents: dict[str, Any],
        settings: Settings,
    ) -> None:
        self.db = db
        self.router = router
        self.agents = agents
        self.settings = settings
        self.graph = MayaGraph(router, agents)

    # -- info -----------------------------------------------------------
    def agent_infos(self) -> list[dict[str, Any]]:
        return [agent.info() for agent in self.agents.values()]

    # -- chat -----------------------------------------------------------
    def chat(
        self,
        message: str,
        *,
        conversation_id: str | None = None,
        forced_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        text = (message or "").strip()
        if not text:
            raise MayaError("The message is empty.", kind="validation", status_code=400)
        if len(text) > self.settings.max_message_chars:
            raise MayaError(
                f"The message is longer than {self.settings.max_message_chars} characters.",
                kind="validation",
                status_code=400,
            )

        conversation = self._resolve_conversation(conversation_id, text)
        history = [
            {"role": row["role"], "content": row["content"]}
            for row in self.db.get_messages(conversation["id"], limit=self.settings.history_messages)
            if row["role"] in {"user", "assistant"}
        ]

        # An open interview or a pending calendar event owns the next message:
        # the reply is an answer or a confirmation, not a new request.
        session_agent = None
        if self.db.get_active_interview(conversation["id"]) is not None:
            session_agent = "interview"
        elif self.db.open_pending_event(conversation["id"]) is not None:
            session_agent = "calendar"

        started = time.perf_counter()
        state = self.graph.run(
            message=text,
            conversation_id=conversation["id"],
            history=history,
            forced_agent=forced_agent,
            session_agent=session_agent,
            metadata=metadata or {},
        )
        result: AgentResult = state["result"]
        decision = state["decision"]
        latency_ms = int((time.perf_counter() - started) * 1000)

        self.db.add_message(conversation["id"], "user", text)
        self.db.add_message(conversation["id"], "assistant", result.answer, agent=result.agent)
        self.db.touch_conversation(conversation["id"])

        agent = self.agents.get(result.agent)
        return {
            "conversation_id": conversation["id"],
            "agent": result.agent,
            "agent_label": agent.label if agent else result.agent,
            "routing": decision.as_dict(),
            "answer": result.answer,
            "sources": result.sources,
            "metadata": result.metadata,
            "provider": result.provider,
            "model": result.model,
            "error": state.get("error"),
            "latency_ms": latency_ms,
        }

    # -- helpers --------------------------------------------------------
    def _resolve_conversation(self, conversation_id: str | None, text: str) -> dict[str, Any]:
        if conversation_id:
            existing = self.db.get_conversation(conversation_id)
            if existing:
                return existing
        title = text.splitlines()[0][:60]
        return self.db.create_conversation(title)
