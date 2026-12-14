"""Job Agent: real job search through Tavily, then an honest summary.

No listing is invented. If the search fails or returns nothing useful, the agent
says so and suggests a better query.
"""

from __future__ import annotations

import json
import re

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.errors import ConfigError
from app.core.prompts import JOB
from app.integrations.search import SearchClient


def build_query(message: str) -> str:
    """Turn a request into a short search query."""
    text = (message or "").strip()
    text = re.sub(
        r"^(?:please\s+)?(?:can\s+you\s+)?(?:find|search|show|get|list|look)\s+(?:me\s+|for\s+)?",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"^(?:the\s+)?(?:latest|current|new|recent)\s+", "", text, flags=re.IGNORECASE)
    text = text.strip(" ?.!")
    if not text:
        return "software developer jobs"
    if not re.search(r"\b(jobs?|openings?|vacanc(?:y|ies)|hiring|roles?|positions?)\b", text, re.IGNORECASE):
        text = f"{text} jobs"
    return text[:160]


class JobAgent(BaseAgent):
    agent_id = "job"
    label = "Job Agent"
    description = "Finds current job listings on the web and summarises them with real links."

    def __init__(self, engine, search: SearchClient) -> None:
        super().__init__(engine)
        self.search = search

    def available(self) -> tuple[bool, str]:
        if not self.engine.configured():
            return False, "GEMINI_API_KEY is not configured."
        if not self.search.configured():
            return False, "TAVILY_API_KEY is not configured."
        return True, ""

    def handle(self, request: AgentRequest) -> AgentResult:
        if not self.search.configured():
            raise ConfigError(
                "The Job Agent needs live search. Add TAVILY_API_KEY to .env and restart the server."
            )
        query = build_query(request.message)
        results = self.search.search(query, max_results=6)
        sources = [result.url for result in results]
        if not results:
            return self._result(
                self.agent_id,
                f'I searched the web for "{query}" and found no listings. Try a different role '
                "or add a city, for example: Python developer jobs in Bengaluru.",
                sources=[],
                metadata={"query": query, "result_count": 0},
            )

        context = json.dumps([result.as_dict() for result in results], ensure_ascii=False)
        prompt = (
            f"User request: {request.message.strip()}\n"
            f"Search query used: {query}\n"
            f"Real search results (JSON):\n{context}\n\n"
            "Write the summary now. Keep every link exactly as given."
        )
        response = self.generate(system=JOB, prompt=prompt)
        return self._result(
            self.agent_id,
            response.text,
            response,
            sources=sources,
            metadata={
                "query": query,
                "result_count": len(results),
                "results": [result.as_dict() for result in results],
            },
        )
