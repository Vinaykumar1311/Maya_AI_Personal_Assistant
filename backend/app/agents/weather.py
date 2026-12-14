"""Weather Agent: real OpenWeatherMap data, with a no-model fallback."""

from __future__ import annotations

import json
import re

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.errors import LLMError
from app.core.prompts import WEATHER
from app.integrations.weather_api import WeatherClient, WeatherReport, format_report

_TRAILING_FILLER = re.compile(
    r"\s+(?:today|now|right now|currently|please|outside|this week|tomorrow)\s*$",
    re.IGNORECASE,
)
_WEATHER_WORD = re.compile(
    r"\b(?:weather|temperature|forecast|rain|raining|humidity|climate)\b", re.IGNORECASE
)

_PLACE_AFTER_KEYWORD = re.compile(
    r"\b(?:weather|temperature|forecast|rain)\b(?:\s+(?:like|today|now))?\s*"
    r"(?:in|for|at|of)\s+(?P<place>[A-Za-z][A-Za-z .'-]{0,60})",
    re.IGNORECASE,
)
_PLACE_BEFORE_KEYWORD = re.compile(
    r"^(?P<place>[A-Za-z][A-Za-z .'-]{0,40}?)\s+(?:weather|temperature|forecast)\b",
    re.IGNORECASE,
)
_PLACE_CAPITALISED = re.compile(r"\b(?:in|at|for)\s+(?P<place>[A-Z][A-Za-z.'-]*)\b")

# Words that look like a place after the pattern match but are not places.
_NOT_A_PLACE = {
    "explain",
    "tell",
    "show",
    "give",
    "what",
    "whats",
    "how",
    "why",
    "when",
    "where",
    "is",
    "are",
    "does",
    "do",
    "can",
    "could",
    "should",
    "will",
    "the",
    "my",
    "here",
    "there",
    "today",
    "tomorrow",
    "general",
    "current",
    "check",
    "get",
    "know",
    "about",
}


def extract_location(message: str) -> str:
    """Find a city in the request. Returns '' when no city is present."""
    text = (message or "").strip()
    if not text or not _WEATHER_WORD.search(text):
        return ""
    for pattern in (_PLACE_AFTER_KEYWORD, _PLACE_BEFORE_KEYWORD, _PLACE_CAPITALISED):
        match = pattern.search(text)
        if not match:
            continue
        place = match.group("place").strip(" .,!?")
        place = _TRAILING_FILLER.sub("", place).strip(" .,!?")
        if place and place.lower() not in _NOT_A_PLACE:
            return place
    return ""


class WeatherAgent(BaseAgent):
    agent_id = "weather"
    label = "Weather Assistant"
    description = "Current weather and conditions for a city, from OpenWeatherMap."

    def __init__(self, engine, weather: WeatherClient) -> None:
        super().__init__(engine)
        self.weather = weather

    def available(self) -> tuple[bool, str]:
        if not self.weather.configured():
            return False, "WEATHER_API_KEY is not configured."
        return True, ""

    def handle(self, request: AgentRequest) -> AgentResult:
        location = str(request.metadata.get("location") or extract_location(request.message))
        if not location:
            return self._result(
                self.agent_id,
                "Which city should I check? For example: weather in Bengaluru.",
                metadata={"location": ""},
            )

        report = self.weather.current(location)
        answer = self._answer_with_model(request, report)
        return self._result(
            self.agent_id,
            answer,
            sources=["https://openweathermap.org/"],
            metadata={"location": report.location, "weather": report.as_dict()},
        )

    def _answer_with_model(self, request: AgentRequest, report: WeatherReport) -> str:
        """Let the model phrase the answer; fall back to a template if it cannot."""
        payload = json.dumps(report.as_dict(), ensure_ascii=False)
        try:
            response = self.generate(
                system=WEATHER,
                prompt=(
                    f"User request: {request.message.strip()}\n"
                    f"Real weather payload (JSON):\n{payload}\n\n"
                    "Write the short report now."
                ),
                temperature=0.2,
            )
            if response.text.strip():
                return response.text.strip()
        except LLMError:
            pass
        return format_report(report)
