"""Live integration tests against the real APIs.

They run only with real keys in the environment and ``MAYA_LIVE=1``:

    MAYA_LIVE=1 GEMINI_API_KEY=... WEATHER_API_KEY=... TAVILY_API_KEY=... \
        python -m pytest tests/test_live.py -v

These calls cost quota. They are not part of the default suite.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("MAYA_LIVE") != "1",
    reason="live tests need MAYA_LIVE=1 and real API keys",
)


def test_gemini_text_call():
    from app.core.llm import LLMEngine

    engine = LLMEngine()
    assert engine.configured()
    text = engine.text(
        system="Answer with one short sentence, no filler.",
        prompt="Name the capital of France.",
        temperature=0.0,
    )
    assert "paris" in text.lower()


def test_gemini_json_call():
    from app.core.llm import LLMEngine

    data = LLMEngine().json(
        system="Return JSON only with the keys answer and confidence.",
        prompt="What is 2 + 2?",
    )
    assert "answer" in data


def test_routing_with_the_real_model():
    from app.core.llm import LLMEngine
    from app.orchestrator.router import IntentRouter

    ids = ["general", "study", "skill_map", "job", "weather", "document", "interview"]
    router = IntentRouter(LLMEngine(), ids)
    decision = router.route("I want to get better at transformers and attention")
    # The model may answer this as a concept question (study) or a learning path
    # (skill_map). Both are valid. A weather, job, document or interview route
    # would be wrong, so the test checks those are never chosen.
    assert decision.agent_id in {"study", "general", "skill_map"}
    assert decision.agent_id not in {"weather", "job", "document", "interview"}
    assert decision.method in {"rules", "llm"}


def test_study_agent_live():
    from app.agents.base import AgentRequest
    from app.agents.study import StudyAgent
    from app.core.llm import LLMEngine

    result = StudyAgent(LLMEngine()).handle(
        AgentRequest(message="Explain what a transformer model is, beginner level.")
    )
    assert len(result.answer) > 80


def test_weather_live():
    from app.integrations.weather_api import WeatherClient

    client = WeatherClient()
    assert client.configured(), "WEATHER_API_KEY is missing"
    report = client.current("Bengaluru")
    assert report.location
    assert report.temperature_c is not None


def test_job_search_live():
    from app.agents.base import AgentRequest
    from app.agents.job import JobAgent
    from app.core.llm import LLMEngine
    from app.integrations.search import SearchClient

    search = SearchClient()
    assert search.configured(), "TAVILY_API_KEY is missing"
    agent = JobAgent(LLMEngine(), search)
    result = agent.handle(AgentRequest(message="Python developer jobs in Bengaluru"))
    assert result.sources
    assert result.answer
