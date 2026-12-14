"""Study Assistant: explains concepts at the level the user asks for."""

from __future__ import annotations

import re

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.prompts import STUDY

_LEVEL_RE = re.compile(r"\b(beginner|basic|simple|intermediate|advanced|expert|deep)\b", re.IGNORECASE)

_LEVEL_MAP = {
    "beginner": "beginner",
    "basic": "beginner",
    "simple": "beginner",
    "intermediate": "intermediate",
    "advanced": "advanced",
    "expert": "advanced",
    "deep": "advanced",
}


def detect_level(message: str) -> str:
    match = _LEVEL_RE.search(message or "")
    if not match:
        return "beginner"
    return _LEVEL_MAP.get(match.group(1).lower(), "beginner")


class StudyAgent(BaseAgent):
    agent_id = "study"
    label = "Study Assistant"
    description = "Explains academic and technical concepts, with examples and a check question."

    def handle(self, request: AgentRequest) -> AgentResult:
        level = detect_level(request.message)
        prompt = (
            f"Question: {request.message.strip()}\n"
            f"Level to use: {level}\n"
            "Teach this concept now. Keep the explanation accurate and concrete."
        )
        response = self.generate(
            system=STUDY,
            prompt=prompt,
            history=request.history,
        )
        return self._result(
            self.agent_id,
            response.text,
            response,
            metadata={"level": level, "question": request.message.strip()},
        )
