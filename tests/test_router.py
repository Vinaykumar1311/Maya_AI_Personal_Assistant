"""Orchestrator routing tests."""

from __future__ import annotations

import pytest

from app.core.errors import LLMError, MayaError
from app.orchestrator.router import IntentRouter
from tests.fakes import FakeEngine

AGENTS = ["general", "study", "skill_map", "job", "weather", "document", "interview"]


def _router(engine: FakeEngine | None = None) -> IntentRouter:
    return IntentRouter(engine or FakeEngine(), AGENTS)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Explain neural networks.", "study"),
        ("What is the weather in Bengaluru?", "weather"),
        ("Create a roadmap to become an AI engineer.", "skill_map"),
        ("Find Python developer jobs.", "job"),
        ("Summarise this PDF.", "document"),
        ("Prepare me for a Java interview.", "interview"),
    ],
)
def test_rules_route_the_example_requests(message, expected):
    decision = _router().route(message)
    assert decision.agent_id == expected
    assert decision.method == "rules"
    assert 0 < decision.confidence <= 1


def test_open_interview_session_keeps_the_conversation():
    decision = _router().route("A class is a blueprint for objects.", session_agent="interview")
    assert decision.agent_id == "interview"
    assert decision.method == "session"
    assert decision.confidence > 0.9


def test_manual_choice_wins_over_rules():
    decision = _router().route("What is the weather in Bengaluru?", forced_agent="study")
    assert decision.agent_id == "study"
    assert decision.method == "manual"
    assert decision.confidence == 1.0


def test_unknown_manual_agent_is_rejected():
    with pytest.raises(MayaError) as excinfo:
        _router().route("hello", forced_agent="nope")
    assert excinfo.value.status_code == 400


def test_unclear_request_goes_to_the_model():
    engine = FakeEngine(json_reply={"agent": "study", "confidence": 0.71, "reason": "asks for teaching"})
    decision = _router(engine).route("I want to get better at transformers")
    assert decision.agent_id == "study"
    assert decision.method == "llm"
    assert decision.confidence == pytest.approx(0.71)


def test_two_rule_matches_go_to_the_model():
    engine = FakeEngine(json_reply={"agent": "weather", "confidence": 0.6, "reason": "tie"})
    decision = _router(engine).route("Weather in Bengaluru and a roadmap for jobs")
    assert decision.method == "llm"
    assert decision.agent_id == "weather"


def test_model_failure_falls_back_to_general():
    engine = FakeEngine(raise_json=LLMError("model down", kind="outage"))
    decision = _router(engine).route("Tell me something interesting")
    assert decision.agent_id == "general"
    assert decision.method == "fallback"


def test_unknown_model_agent_falls_back_to_general():
    engine = FakeEngine(json_reply={"agent": "made_up", "confidence": 0.9, "reason": "bad"})
    decision = _router(engine).route("Tell me something interesting")
    assert decision.agent_id == "general"
    assert decision.method == "llm"


def test_no_engine_falls_back_to_general():
    engine = FakeEngine(is_configured=False)
    decision = _router(engine).route("Tell me something interesting")
    assert decision.agent_id == "general"
    assert decision.method == "fallback"
