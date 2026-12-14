"""Intent routing.

Two layers:
1. Deterministic rules. Clear requests (weather, PDF, interviews, jobs, roadmaps)
   route without a model call. This is fast, free and testable.
2. LLM classification with JSON output. It handles everything the rules are not
   sure about. If the model fails, the request goes to the general agent.

A manual agent choice from the UI always wins.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from app.core.errors import LLMError, MayaError
from app.core.llm import LLMEngine
from app.core.prompts import ORCHESTRATOR

logger = logging.getLogger(__name__)

# Confidence used by the rule layer. A direct match is not certain, so it stays
# below a manual choice and is always reported to the UI.
RULE_CONFIDENCE = 0.82


@dataclass
class RouteDecision:
    agent_id: str
    confidence: float
    reason: str
    method: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent_id,
            "confidence": round(self.confidence, 2),
            "reason": self.reason,
            "method": self.method,
        }


@dataclass(frozen=True)
class Rule:
    agent_id: str
    pattern: re.Pattern[str]
    reason: str
    weight: int = 1


# Order matters only for equal scores: earlier rules win.
RULES: tuple[Rule, ...] = (
    Rule(
        "weather",
        re.compile(r"\b(?:weather|temperature|forecast|humidity|raining|rain expected)\b", re.IGNORECASE),
        "The request asks for weather information.",
        weight=3,
    ),
    Rule(
        "document",
        re.compile(
            r"\b(?:pdf|document|paper|thesis|report|uploaded file)\b"
            r"|\bsummari[sz]e (?:this|the) (?:pdf|document|file|paper)\b",
            re.IGNORECASE,
        ),
        "The request refers to a document or PDF.",
        weight=3,
    ),
    Rule(
        "interview",
        re.compile(r"\b(?:interview|interviewer|mock interview)\b", re.IGNORECASE),
        "The request is about interview practice.",
        weight=3,
    ),
    Rule(
        "gmail",
        re.compile(
            r"\b(?:email|emails|gmail|inbox|mails?|unread (?:email|mail|message)s?)\b"
            r"|\bmessages? (?:from|about|with)\b"
            r"|\bwhat did .+ (?:say|write|email)\b",
            re.IGNORECASE,
        ),
        "The request is about reading email.",
        weight=3,
    ),
    Rule(
        "calendar",
        re.compile(
            r"\b(?:calendar|schedule|meetings?|appointments?|events?|agenda)\b"
            r"|\b(?:book|create|add|set up|arrange) (?:a |an )?(?:meeting|call|appointment|event)\b"
            r"|\b(?:busy|free time|availability|what do i have)\b",
            re.IGNORECASE,
        ),
        "The request is about the calendar or an event.",
        weight=3,
    ),
    Rule(
        "job",
        re.compile(
            r"\b(?:jobs?|job openings?|vacanc(?:y|ies)|hiring|openings?|job search)\b",
            re.IGNORECASE,
        ),
        "The request asks for job opportunities.",
        weight=3,
    ),
    Rule(
        "skill_map",
        re.compile(
            r"\b(?:roadmap|skill map|learning path|learning roadmap|career path|career roadmap"
            r"|skills? (?:to|i) (?:need|learn)|become an? [\w ]{2,30})\b",
            re.IGNORECASE,
        ),
        "The request asks for a skill map or learning roadmap.",
        weight=3,
    ),
    Rule(
        "desktop",
        re.compile(
            r"\b(?:open|launch|start|visit|go to)\b",
            re.IGNORECASE,
        ),
        "The request asks to open an application or website.",
        weight=2,
    ),
    Rule(
        "study",
        re.compile(
            r"\b(?:explain|what is|what are|how does|how do|why does|define|teach me"
            r"|difference between|concept of|help me understand)\b",
            re.IGNORECASE,
        ),
        "The request asks for an explanation of a concept.",
        weight=2,
    ),
)


class IntentRouter:
    """Select one agent for a message."""

    def __init__(self, engine: LLMEngine, agent_ids: list[str]) -> None:
        self.engine = engine
        self.agent_ids = agent_ids

    # -- public ---------------------------------------------------------
    def route(
        self,
        message: str,
        forced_agent: str | None = None,
        session_agent: str | None = None,
    ) -> RouteDecision:
        text = (message or "").strip()
        if forced_agent:
            if forced_agent not in self.agent_ids:
                raise MayaError(
                    f"Unknown agent '{forced_agent}'. Choose one of: {', '.join(self.agent_ids)}.",
                    kind="routing",
                    status_code=400,
                )
            return RouteDecision(forced_agent, 1.0, "The user selected this agent.", "manual")

        # An open interview session keeps the conversation, even when the next
        # message is a plain answer with no interview keyword.
        if session_agent and session_agent in self.agent_ids:
            return RouteDecision(
                session_agent,
                0.95,
                f"An active {session_agent} session is open in this conversation.",
                "session",
            )

        rule_decision = self._route_with_rules(text)
        if rule_decision is not None:
            return rule_decision

        try:
            return self._route_with_model(text)
        except (LLMError, MayaError) as exc:
            logger.info("LLM routing unavailable (%s); using the general agent.", exc)
            return RouteDecision(
                "general",
                0.3,
                "Routing model unavailable, so the general agent answered.",
                "fallback",
            )

    # -- layers ---------------------------------------------------------
    def _route_with_rules(self, text: str) -> RouteDecision | None:
        scores: dict[str, int] = {}
        reasons: dict[str, str] = {}
        for rule in RULES:
            if rule.agent_id not in self.agent_ids:
                continue
            if rule.pattern.search(text):
                scores[rule.agent_id] = scores.get(rule.agent_id, 0) + rule.weight
                reasons.setdefault(rule.agent_id, rule.reason)
        if not scores:
            return None
        best = max(scores.values())
        winners = [agent for agent, score in scores.items() if score == best]
        if len(winners) > 1:
            # Two specialists match equally: let the model decide.
            return None
        agent_id = winners[0]
        return RouteDecision(agent_id, RULE_CONFIDENCE, reasons[agent_id], "rules")

    def _route_with_model(self, text: str) -> RouteDecision:
        if not self.engine.configured():
            return RouteDecision(
                "general", 0.3, "No LLM key is configured, so the general agent answered.", "fallback"
            )
        system = ORCHESTRATOR.format(agents=", ".join(self.agent_ids))
        data = self.engine.json(system=system, prompt=f"User request: {text}")
        agent_id = str(data.get("agent") or "").strip()
        if agent_id not in self.agent_ids:
            agent_id = "general"
        try:
            confidence = float(data.get("confidence") or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(confidence, 1.0))
        reason = str(data.get("reason") or "The model selected this agent.").strip()
        return RouteDecision(agent_id, confidence, reason, "llm")
