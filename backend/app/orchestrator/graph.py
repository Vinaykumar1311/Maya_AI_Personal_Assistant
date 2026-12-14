"""LangGraph orchestration.

Two nodes make the flow explicit and inspectable:

    START -> route -> run_agent -> END

``route`` selects one agent. ``run_agent`` calls it and turns a failure into a
clear error result instead of an exception. The graph is small on purpose: the
value is a visible, testable routing step, not extra machinery.
"""

from __future__ import annotations

import logging
import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentRequest, AgentResult
from app.core.errors import MayaError
from app.orchestrator.router import IntentRouter, RouteDecision

logger = logging.getLogger(__name__)


class OrchestratorState(TypedDict, total=False):
    message: str
    conversation_id: str
    history: list[dict[str, str]]
    forced_agent: str | None
    session_agent: str | None
    metadata: dict[str, Any]
    decision: RouteDecision
    result: AgentResult
    error: dict[str, str] | None
    started_at: float


class MayaGraph:
    """Compiled routing graph over the agent registry."""

    def __init__(self, router: IntentRouter, agents: dict[str, Any]) -> None:
        self.router = router
        self.agents = agents
        self._app = self._build()

    def _build(self):
        graph = StateGraph(OrchestratorState)
        graph.add_node("route", self._route_node)
        graph.add_node("run_agent", self._run_node)
        graph.add_edge(START, "route")
        graph.add_edge("route", "run_agent")
        graph.add_edge("run_agent", END)
        return graph.compile()

    # -- nodes ----------------------------------------------------------
    def _route_node(self, state: OrchestratorState) -> OrchestratorState:
        decision = self.router.route(
            state["message"],
            state.get("forced_agent"),
            state.get("session_agent"),
        )
        return {"decision": decision}

    def _run_node(self, state: OrchestratorState) -> OrchestratorState:
        decision = state["decision"]
        agent = self.agents[decision.agent_id]
        request = AgentRequest(
            message=state["message"],
            conversation_id=state["conversation_id"],
            history=list(state.get("history") or []),
            metadata=dict(state.get("metadata") or {}),
        )
        try:
            result = agent.handle(request)
            return {"result": result, "error": None}
        except MayaError as exc:
            return {
                "result": AgentResult(
                    agent=decision.agent_id,
                    answer=exc.message,
                    metadata={"error_kind": exc.kind},
                ),
                "error": {"kind": exc.kind, "message": exc.message},
            }
        except Exception:  # never leak a traceback to the user
            logger.exception("Agent %s failed", decision.agent_id)
            return {
                "result": AgentResult(
                    agent=decision.agent_id,
                    answer="The agent failed unexpectedly. The server log has the detail.",
                    metadata={"error_kind": "internal"},
                ),
                "error": {
                    "kind": "internal",
                    "message": "The agent failed unexpectedly. The server log has the detail.",
                },
            }

    # -- public ---------------------------------------------------------
    def run(
        self,
        *,
        message: str,
        conversation_id: str,
        history: list[dict[str, str]],
        forced_agent: str | None = None,
        session_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> OrchestratorState:
        state: OrchestratorState = {
            "message": message,
            "conversation_id": conversation_id,
            "history": history,
            "forced_agent": forced_agent,
            "session_agent": session_agent,
            "metadata": metadata or {},
            "started_at": time.perf_counter(),
        }
        return self._app.invoke(state)
