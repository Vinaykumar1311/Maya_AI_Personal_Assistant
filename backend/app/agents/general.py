"""General conversation agent.

Used for greetings, small requests and anything no specialist owns. It also
tells the user which specialist fits when the request is clearly specialised.
"""

from __future__ import annotations

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.prompts import GENERAL


class GeneralAgent(BaseAgent):
    agent_id = "general"
    label = "Maya (general)"
    description = "General conversation and small questions that need no specialist."

    def handle(self, request: AgentRequest) -> AgentResult:
        response = self.generate(
            system=GENERAL,
            prompt=request.message,
            history=request.history,
        )
        return self._result(self.agent_id, response.text, response)
