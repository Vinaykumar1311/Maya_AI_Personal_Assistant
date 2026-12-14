"""Phase 5 integration tests: routing, sessions and pending confirmations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.core.errors import LLMError, MayaError
from app.orchestrator.router import IntentRouter
from tests.fakes import FakeEngine

AGENTS = [
    "general", "study", "skill_map", "job", "weather", "document",
    "interview", "gmail", "calendar",
]

TZ = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)


def _router(engine=None) -> IntentRouter:
    return IntentRouter(engine or FakeEngine(), AGENTS)


# -- rule routing -------------------------------------------------------
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Show my latest emails", "gmail"),
        ("Search emails from Asha", "gmail"),
        ("What is in my inbox?", "gmail"),
        ("Summarise my unread emails", "gmail"),
        ("What meetings do I have today?", "calendar"),
        ("Show my upcoming events", "calendar"),
        ("Create an event called Review on Friday at 3 PM", "calendar"),
        ("Book a meeting with my team tomorrow", "calendar"),
        ("What is my schedule this week?", "calendar"),
    ],
)
def test_rules_route_gmail_and_calendar(message, expected):
    decision = _router().route(message)
    assert decision.agent_id == expected
    assert decision.method == "rules"


def test_rules_still_route_the_original_agents():
    cases = [
        ("Explain neural networks.", "study"),
        ("What is the weather in Bengaluru?", "weather"),
        ("Create a roadmap to become an AI engineer.", "skill_map"),
        ("Find Python developer jobs.", "job"),
        ("Summarise this PDF.", "document"),
        ("Prepare me for a Java interview.", "interview"),
    ]
    for message, expected in cases:
        decision = _router().route(message)
        assert decision.agent_id == expected, message


def test_calendar_and_gmail_tie_goes_to_the_model():
    engine = FakeEngine(json_reply={"agent": "calendar", "confidence": 0.6, "reason": "tie"})
    decision = _router(engine).route("Show my emails and my calendar")
    assert decision.method == "llm"
    assert decision.agent_id == "calendar"


def test_model_failure_falls_back_to_general_for_new_intents():
    engine = FakeEngine(raise_json=LLMError("model down", kind="outage"))
    decision = _router(engine).route("Tell me something interesting")
    assert decision.agent_id == "general"
    assert decision.method == "fallback"


def test_no_engine_falls_back_to_general():
    engine = FakeEngine(is_configured=False)
    decision = _router(engine).route("Tell me something interesting")
    assert decision.agent_id == "general"
    assert decision.method == "fallback"


# -- session routing ----------------------------------------------------
def test_session_routing_for_calendar_pending():
    decision = _router().route("yes", session_agent="calendar")
    assert decision.agent_id == "calendar"
    assert decision.method == "session"
    assert decision.confidence > 0.9


def test_session_routing_for_interview_is_unchanged():
    decision = _router().route("A class is a blueprint.", session_agent="interview")
    assert decision.agent_id == "interview"
    assert decision.method == "session"


def test_standalone_yes_without_session_does_not_route_to_calendar():
    decision = _router().route("yes")
    assert decision.agent_id != "calendar"


def test_unrelated_message_does_not_create_a_session():
    decision = _router().route("What is the weather today?")
    assert decision.agent_id == "weather"


# -- ChatService pending confirmation -----------------------------------
def _pending_draft() -> dict:
    return {
        "title": "Review",
        "date": "2026-12-15",
        "start_time": "10:00",
        "end_time": "11:00",
        "timezone": "Asia/Kolkata",
        "start": "2026-12-15T10:00:00+05:30",
        "end": "2026-12-15T11:00:00+05:30",
        "location": "",
        "description": "",
        "fingerprint": "fp-test",
    }


def test_pending_yes_routes_to_calendar_and_is_handled(services):
    db = services.db
    conversation = db.create_conversation("pending yes")
    db.create_pending_event(
        conversation_id=conversation["id"],
        draft=_pending_draft(),
        fingerprint="fp-test",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    result = services.service.chat("yes", conversation_id=conversation["id"])
    assert result["agent"] == "calendar"
    assert result["routing"]["method"] == "session"
    # Calendar is not connected in tests, so it reports that rather than creating.
    assert result["metadata"].get("connected") is False or "not connected" in result["answer"]


def test_pending_no_declines_safely(services):
    db = services.db
    conversation = db.create_conversation("pending no")
    pending = db.create_pending_event(
        conversation_id=conversation["id"],
        draft=_pending_draft(),
        fingerprint="fp-test-2",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    result = services.service.chat("no", conversation_id=conversation["id"])
    assert result["agent"] == "calendar"
    assert result["routing"]["method"] == "session"
    assert result["metadata"].get("cancelled") is True
    assert db.get_pending_event(pending["id"])["status"] == "cancelled"


def test_expired_pending_is_reported(services):
    db = services.db
    conversation = db.create_conversation("expired")
    db.create_pending_event(
        conversation_id=conversation["id"],
        draft=_pending_draft(),
        fingerprint="fp-expired",
        created_at=(datetime.now(timezone.utc) - timedelta(minutes=40)).isoformat(timespec="seconds"),
    )
    result = services.service.chat("yes", conversation_id=conversation["id"])
    assert result["agent"] == "calendar"
    assert result["metadata"].get("expired") is True
    assert "expired" in result["answer"]


def test_unrelated_conversation_yes_does_not_touch_calendar(services):
    db = services.db
    conv_with_pending = db.create_conversation("with pending")
    db.create_pending_event(
        conversation_id=conv_with_pending["id"],
        draft=_pending_draft(),
        fingerprint="fp-other",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    other = db.create_conversation("other")
    result = services.service.chat("yes", conversation_id=other["id"])
    assert result["agent"] != "calendar"
    # The pending event in the first conversation is untouched.
    assert db.open_pending_event(conv_with_pending["id"]) is not None


def test_pending_yes_with_extra_words_does_not_confirm(services):
    db = services.db
    conversation = db.create_conversation("extra")
    pending = db.create_pending_event(
        conversation_id=conversation["id"],
        draft=_pending_draft(),
        fingerprint="fp-extra",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    result = services.service.chat("yes but move it to 4 PM", conversation_id=conversation["id"])
    # Not a clean yes: the pending stays open.
    assert db.get_pending_event(pending["id"])["status"] == "pending"
    assert result["metadata"].get("created") is not True


def test_interview_session_still_takes_priority_over_pending(services):
    db = services.db
    conversation = db.create_conversation("both")
    # An active interview session wins even if a pending event exists.
    db.create_pending_event(
        conversation_id=conversation["id"],
        draft=_pending_draft(),
        fingerprint="fp-both",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    session = db.create_interview(conversation["id"], "Python", "beginner")
    assert session is not None
    result = services.service.chat("yes", conversation_id=conversation["id"])
    assert result["agent"] == "interview"


# -- write blocking through the agents ----------------------------------
def test_gmail_write_request_is_blocked(services):
    # Use the agent directly: routing is not needed for the safety check.
    agent = services.agents["gmail"]
    result = agent.handle(__import__("app.agents.base", fromlist=["AgentRequest"]).AgentRequest(
        message="Send an email to Asha", conversation_id="x"
    ))
    assert "only read" in result.answer.lower() or "cannot" in result.answer.lower()


def test_calendar_write_request_is_blocked(services):
    agent = services.agents["calendar"]
    result = agent.handle(__import__("app.agents.base", fromlist=["AgentRequest"]).AgentRequest(
        message="Delete my 9 AM meeting", conversation_id="x"
    ))
    assert "cannot" in result.answer.lower() or "only read" in result.answer.lower()


def test_gmail_agent_is_registered_and_available_in_info(services):
    ids = [info["id"] for info in services.service.agent_infos()]
    assert "gmail" in ids and "calendar" in ids


def test_forced_agent_rejects_unknown_id(services):
    with pytest.raises(MayaError):
        services.service.chat("hello", forced_agent="nope")
