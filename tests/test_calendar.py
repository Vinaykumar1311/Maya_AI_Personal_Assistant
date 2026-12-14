"""Google Calendar tests. Every Google call is a fake; nothing touches the network."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.agents.base import AgentRequest
from app.agents.calendar_agent import (
    READ_ONLY_REFUSAL,
    CalendarAgent,
    days_ahead,
    detect_intent,
    format_events,
    rule_draft,
    validate_draft,
)
from app.core.config import Settings
from app.core.errors import ConfigError, LLMError, MayaError
from app.integrations import calendar_api
from app.integrations.calendar_api import (
    CalendarClient,
    CalendarEvent,
    day_bounds,
    parse_event,
    resolve_timezone,
)
from app.storage.db import Database
from tests.fakes import FakeEngine

TZ = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)  # a Monday
TODAY = NOW.date()
TOMORROW = TODAY + timedelta(days=1)


class FakeHttpError(Exception):
    def __init__(self, status: int, text: str = "") -> None:
        super().__init__(text or f"HTTP {status}")
        self.resp = SimpleNamespace(status=status)


class FakeRequest:
    def __init__(self, result=None, error: Exception | None = None) -> None:
        self._result = result
        self._error = error

    def execute(self):
        if self._error is not None:
            raise self._error
        return self._result


def _event(
    event_id: str = "e1",
    *,
    title: str = "Standup",
    start: str = "2026-12-14T09:00:00+05:30",
    end: str = "2026-12-14T09:15:00+05:30",
    all_day: bool = False,
    location: str = "",
    description: str = "",
) -> dict:
    start_block = {"date": start[:10]} if all_day else {"dateTime": start}
    end_block = {"date": end[:10]} if all_day else {"dateTime": end}
    return {
        "id": event_id,
        "summary": title,
        "start": start_block,
        "end": end_block,
        "location": location,
        "description": description,
        "htmlLink": f"https://calendar.google.com/event?eid={event_id}",
        "status": "confirmed",
    }


class FakeEvents:
    def __init__(self, items: list[dict], errors: dict | None = None) -> None:
        self.items = items
        self.errors = errors or {}
        self.calls: list = []

    def list(self, **kwargs):
        self.calls.append(("list", kwargs))
        if "list" in self.errors:
            return FakeRequest(error=self.errors["list"])
        return FakeRequest({"items": self.items[: int(kwargs.get("maxResults") or 10)]})

    def insert(self, **kwargs):
        self.calls.append(("insert", kwargs))
        if "insert" in self.errors:
            return FakeRequest(error=self.errors["insert"])
        body = kwargs.get("body") or {}
        created = _event(
            "evt-new",
            title=body.get("summary", ""),
            start=(body.get("start") or {}).get("dateTime", ""),
            end=(body.get("end") or {}).get("dateTime", ""),
            location=body.get("location", ""),
            description=body.get("description", ""),
        )
        created["htmlLink"] = "https://calendar.google.com/event?eid=evt-new"
        return FakeRequest(created)


class FakeService:
    def __init__(self, items: list[dict] | None = None, errors: dict | None = None) -> None:
        self.events_api = FakeEvents(items or [], errors)

    def events(self):
        return self.events_api


def _client(items: list[dict] | None = None, errors: dict | None = None):
    service = FakeService(items, errors)
    return CalendarClient(Settings(google_timezone="Asia/Kolkata"), service=service), service


def _agent(tmp_path, *, engine=None, items=None, errors=None, clock=None, timezone_name="Asia/Kolkata"):
    db = Database(tmp_path / "calendar.db")
    service = FakeService(items, errors)
    settings = Settings(google_timezone=timezone_name)
    client = CalendarClient(settings, service=service)
    agent = CalendarAgent(
        engine or FakeEngine(),
        client,
        db,
        settings,
        clock=clock or (lambda: NOW),
    )
    return agent, db, service


MODEL_DRAFT = {
    "title": "Project Review",
    "date": TOMORROW.isoformat(),
    "start_time": "15:00",
    "end_time": "16:00",
    "duration_minutes": 0,
    "location": "Room 4",
    "description": "",
    "timezone": "Asia/Kolkata",
}


# -- timezone and parsing ----------------------------------------------
def test_resolve_timezone():
    assert str(resolve_timezone("Asia/Kolkata")) == "Asia/Kolkata"
    with pytest.raises(ConfigError) as excinfo:
        resolve_timezone("Mars/Olympus")
    assert "Unknown timezone" in excinfo.value.message


def test_day_bounds_use_the_configured_timezone():
    start, end = day_bounds(date(2026, 12, 14), TZ)
    assert start == "2026-12-14T00:00:00+05:30"
    assert end == "2026-12-15T00:00:00+05:30"


def test_parse_event_with_datetime():
    event = parse_event(_event(location="Room 1", description="Daily sync"))
    assert event.title == "Standup"
    assert event.all_day is False
    assert event.start.startswith("2026-12-14T09:00")
    assert event.location == "Room 1"
    assert event.html_link.endswith("eid=e1")


def test_parse_event_all_day():
    event = parse_event(_event(all_day=True))
    assert event.all_day is True
    assert event.start == "2026-12-14"


def test_parse_event_without_a_title():
    assert parse_event({"id": "x", "start": {"date": "2026-12-14"}}).title == "(no title)"


def test_parse_event_rejects_non_object():
    with pytest.raises(ValueError):
        parse_event("nope")  # type: ignore[arg-type]


# -- client reads -------------------------------------------------------
def test_today_uses_local_day_bounds():
    client, service = _client([_event()])
    events = client.today()
    assert len(events) == 1
    kwargs = service.events_api.calls[0][1]
    assert kwargs["calendarId"] == "primary"
    assert kwargs["timeMin"].endswith("T00:00:00+05:30")
    assert kwargs["timeMax"].endswith("T00:00:00+05:30")
    assert datetime.fromisoformat(kwargs["timeMax"]) - datetime.fromisoformat(kwargs["timeMin"]) == timedelta(days=1)
    assert kwargs["singleEvents"] is True
    assert kwargs["orderBy"] == "startTime"
    assert kwargs["timeZone"] == "Asia/Kolkata"


def test_upcoming_asks_for_the_requested_days():
    client, service = _client([_event(), _event("e2", title="Review")])
    events = client.upcoming(days=3, limit=5)
    assert len(events) == 2
    kwargs = service.events_api.calls[0][1]
    assert kwargs["maxResults"] == 5
    start = datetime.fromisoformat(kwargs["timeMin"])
    end = datetime.fromisoformat(kwargs["timeMax"])
    assert (end - start).days == 3


def test_empty_calendar_returns_an_empty_list():
    client, _ = _client([])
    assert client.today() == []
    assert client.upcoming() == []


def test_broken_event_is_skipped():
    client, _ = _client([_event(), "broken"])  # type: ignore[list-item]
    assert [event.id for event in client.today()] == ["e1"]


# -- client create ------------------------------------------------------
def test_create_event_sends_the_expected_body():
    client, service = _client([])
    event = client.create_event(
        title="Project Review",
        start="2026-12-15T15:00:00+05:30",
        end="2026-12-15T16:00:00+05:30",
        timezone_name="Asia/Kolkata",
        location="Room 4",
        description="Quarterly review",
    )
    assert event.id == "evt-new"
    assert event.html_link
    name, kwargs = service.events_api.calls[0]
    assert name == "insert"
    assert kwargs["calendarId"] == "primary"
    assert kwargs["sendUpdates"] == "none"
    assert kwargs["body"]["summary"] == "Project Review"
    assert kwargs["body"]["start"] == {
        "dateTime": "2026-12-15T15:00:00+05:30",
        "timeZone": "Asia/Kolkata",
    }
    assert kwargs["body"]["location"] == "Room 4"
    assert "attendees" not in kwargs["body"]


def test_create_event_without_optional_fields():
    client, service = _client([])
    client.create_event(
        title="Meeting",
        start="2026-12-15T10:00:00+05:30",
        end="2026-12-15T11:00:00+05:30",
        timezone_name="Asia/Kolkata",
    )
    body = service.events_api.calls[0][1]["body"]
    assert "location" not in body and "description" not in body


# -- security: no update or delete -------------------------------------
def test_client_has_no_update_or_delete_methods():
    for name in ("update", "patch", "delete", "move", "cancel", "update_event", "delete_event"):
        assert not hasattr(CalendarClient, name)


def test_calendar_source_has_no_update_or_delete_api_calls():
    source = Path(calendar_api.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "events().update",
        "events().patch",
        "events().delete",
        "events().move",
        "import_(",
        "instances(",
    ):
        assert forbidden not in source


def test_only_list_and_insert_are_called():
    client, service = _client([_event()])
    client.today()
    client.create_event(
        title="X",
        start="2026-12-15T10:00:00+05:30",
        end="2026-12-15T11:00:00+05:30",
        timezone_name="Asia/Kolkata",
    )
    assert {name for name, _ in service.events_api.calls} == {"list", "insert"}


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, "Connect the account again"),
        (403, "refused the request"),
        (404, "not found"),
        (429, "rate limit"),
        (500, "unavailable right now"),
    ],
)
def test_api_errors_are_clear(status, expected):
    client, _ = _client(errors={"list": FakeHttpError(status)})
    with pytest.raises(MayaError) as excinfo:
        client.today()
    assert expected in excinfo.value.message


def test_network_error_is_clear():
    client, _ = _client(errors={"list": OSError("offline")})
    with pytest.raises(MayaError) as excinfo:
        client.today()
    assert "not reachable" in excinfo.value.message


def test_insert_failure_is_reported():
    client, _ = _client(errors={"insert": FakeHttpError(403)})
    with pytest.raises(MayaError) as excinfo:
        client.create_event(
            title="X",
            start="2026-12-15T10:00:00+05:30",
            end="2026-12-15T11:00:00+05:30",
            timezone_name="Asia/Kolkata",
        )
    assert "refused the request" in excinfo.value.message


# -- draft validation ---------------------------------------------------
def test_validate_draft_builds_datetimes():
    draft = validate_draft(MODEL_DRAFT, timezone_name="Asia/Kolkata", now=NOW)
    assert draft.start == f"{TOMORROW.isoformat()}T15:00:00+05:30"
    assert draft.end == f"{TOMORROW.isoformat()}T16:00:00+05:30"
    assert draft.title == "Project Review"
    assert draft.fingerprint


def test_validate_draft_defaults_to_one_hour():
    data = {**MODEL_DRAFT, "end_time": "", "duration_minutes": 0}
    draft = validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)
    assert draft.end_time == "16:00"


def test_validate_draft_uses_duration():
    data = {**MODEL_DRAFT, "end_time": "", "duration_minutes": 90}
    draft = validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)
    assert draft.end_time == "16:30"


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"date": ""}, "need a date"),
        ({"start_time": ""}, "need a start time"),
        ({"date": "15-12-2026"}, "date is not valid"),
        ({"start_time": "25:99"}, "start time is not valid"),
        ({"end_time": "14:00"}, "end time must be after"),
        ({"timezone": "Nowhere/Land"}, "Unknown timezone"),
    ],
)
def test_validate_draft_rejects_bad_input(changes, expected):
    data = {**MODEL_DRAFT, **changes}
    with pytest.raises(MayaError) as excinfo:
        validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)
    assert expected in excinfo.value.message


def test_validate_draft_rejects_a_past_time():
    data = {**MODEL_DRAFT, "date": TODAY.isoformat(), "start_time": "09:00", "end_time": "10:00"}
    with pytest.raises(MayaError) as excinfo:
        validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)
    assert "already passed" in excinfo.value.message


def test_validate_draft_rejects_a_date_too_far_ahead():
    data = {**MODEL_DRAFT, "date": "2029-01-01"}
    with pytest.raises(MayaError) as excinfo:
        validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)
    assert "too far ahead" in excinfo.value.message


# -- rule parser --------------------------------------------------------
@pytest.mark.parametrize(
    ("message", "day", "start", "end", "title"),
    [
        ("Schedule a meeting tomorrow at 10 AM", TOMORROW, "10:00", "11:00", "Meeting"),
        ("Create an event called Project Review on Friday at 3 PM", date(2026, 12, 18), "15:00", "16:00", "Project Review"),
        ("Add a meeting with my team next Monday for one hour", date(2026, 12, 21), "", "", "Meeting with my team"),
        ("Book a call today at 14:30 for 30 minutes", TODAY, "14:30", "15:00", "Meeting"),
        ('Create an event named "Sprint demo" on 2026-12-20 at 09:00', date(2026, 12, 20), "09:00", "10:00", "Sprint demo"),
    ],
)
def test_rule_draft_reads_dates_times_and_titles(message, day, start, end, title):
    data = rule_draft(message, now=NOW, timezone_name="Asia/Kolkata")
    assert data["date"] == day.isoformat()
    assert data["title"] == title
    if start:
        draft = validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)
        assert draft.start_time == start
        assert draft.end_time == end


def test_rule_draft_without_a_time_is_incomplete():
    data = rule_draft("Schedule a meeting tomorrow", now=NOW, timezone_name="Asia/Kolkata")
    assert data["start_time"] == ""
    with pytest.raises(MayaError):
        validate_draft(data, timezone_name="Asia/Kolkata", now=NOW)


# -- pending storage ----------------------------------------------------
def test_pending_event_lifecycle(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    pending = db.create_pending_event(conversation_id="c1", draft={"title": "X"}, fingerprint="f1")
    assert db.open_pending_event("c1")["id"] == pending["id"]
    claimed = db.claim_pending_event(pending["id"])
    assert claimed is not None and claimed["status"] == "creating"
    assert db.claim_pending_event(pending["id"]) is None
    db.finish_pending_event(pending["id"], status="created", event_id="e1", event_link="https://x")
    assert db.open_pending_event("c1") is None
    assert db.find_created_event("f1")["event_id"] == "e1"


def test_release_returns_a_claimed_event_to_pending(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    pending = db.create_pending_event(conversation_id="", draft={}, fingerprint="f2")
    db.claim_pending_event(pending["id"])
    db.release_pending_event(pending["id"])
    assert db.get_pending_event(pending["id"])["status"] == "pending"


def test_deleting_a_conversation_also_removes_its_pending_events(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    conversation = db.create_conversation("chat")
    db.create_pending_event(conversation_id=conversation["id"], draft={}, fingerprint="f3")
    db.delete_conversation(conversation["id"])
    assert db.open_pending_event(conversation["id"]) is None


# -- agent reads --------------------------------------------------------
def test_agent_lists_today(tmp_path):
    agent, _, _ = _agent(tmp_path, items=[_event(location="Room 1")])
    result = agent.handle(AgentRequest(message="What meetings do I have today?"))
    assert "Standup" in result.answer
    assert "09:00–09:15" in result.answer
    assert "Room 1" in result.answer
    assert result.metadata["intent"] == "today"
    assert result.metadata["result_count"] == 1


def test_agent_reports_an_empty_day(tmp_path):
    agent, _, _ = _agent(tmp_path)
    result = agent.handle(AgentRequest(message="What is on my calendar today?"))
    assert "No events found" in result.answer


def test_agent_lists_upcoming_days(tmp_path):
    agent, _, service = _agent(tmp_path, items=[_event()])
    result = agent.handle(AgentRequest(message="Show my upcoming events for the next 3 days"))
    assert result.metadata["days"] == 3
    kwargs = service.events_api.calls[0][1]
    assert (datetime.fromisoformat(kwargs["timeMax"]) - datetime.fromisoformat(kwargs["timeMin"])).days == 3


def test_agent_answers_a_question_with_the_model(tmp_path):
    engine = FakeEngine(text="Your first meeting is Standup at 09:00.")
    agent, _, _ = _agent(tmp_path, engine=engine, items=[_event()])
    result = agent.handle(AgentRequest(message="What is my first meeting?"))
    assert result.answer == "Your first meeting is Standup at 09:00."
    assert "Standup" in engine.calls[0]["prompt"]


def test_agent_question_falls_back_to_the_list(tmp_path):
    engine = FakeEngine()
    engine.generate = lambda **kwargs: (_ for _ in ()).throw(LLMError("down", kind="outage"))
    agent, _, _ = _agent(tmp_path, engine=engine, items=[_event()])
    result = agent.handle(AgentRequest(message="How many meetings do I have?"))
    assert "Standup" in result.answer


def test_agent_formats_all_day_events(tmp_path):
    agent, _, _ = _agent(tmp_path, items=[_event(all_day=True, title="Holiday")])
    result = agent.handle(AgentRequest(message="What is today?"))
    assert "Holiday" in result.answer
    assert "all day" in result.answer


# -- agent create flow --------------------------------------------------
def test_create_asks_for_confirmation_and_calls_no_api(tmp_path):
    agent, db, service = _agent(tmp_path, engine=FakeEngine(json_replies=[MODEL_DRAFT]))
    result = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    assert "please confirm" in result.answer
    assert "Project Review" in result.answer
    assert result.metadata["requires_confirmation"] is True
    assert result.metadata["created"] is False
    assert service.events_api.calls == []
    assert db.open_pending_event("c1") is not None


def test_confirm_creates_the_event_once(tmp_path):
    agent, db, service = _agent(tmp_path, engine=FakeEngine(json_replies=[MODEL_DRAFT]))
    agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    result = agent.handle(AgentRequest(message="yes", conversation_id="c1"))
    assert result.metadata["created"] is True
    assert result.metadata["duplicate"] is False
    assert "Event created" in result.answer
    assert "google.com" in result.answer
    inserts = [call for call in service.events_api.calls if call[0] == "insert"]
    assert len(inserts) == 1
    assert inserts[0][1]["body"]["summary"] == "Project Review"


def test_second_confirmation_does_not_create_again(tmp_path):
    engine = FakeEngine(json_replies=[MODEL_DRAFT])
    agent, db, service = _agent(tmp_path, engine=engine)
    first = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    pending_id = first.metadata["pending_id"]
    agent.handle(AgentRequest(message="yes", conversation_id="c1"))

    again = agent.confirm(pending_id)
    assert again.metadata["duplicate"] is True
    assert again.metadata["created"] is False
    assert "already on your calendar" in again.answer
    assert len([call for call in service.events_api.calls if call[0] == "insert"]) == 1


def test_same_details_in_a_new_conversation_are_not_duplicated(tmp_path):
    agent, db, service = _agent(tmp_path, engine=FakeEngine(json_replies=[MODEL_DRAFT, MODEL_DRAFT]))
    agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    agent.handle(AgentRequest(message="yes", conversation_id="c1"))

    second = agent.handle(
        AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c2")
    )
    assert second.metadata["duplicate"] is True
    assert db.open_pending_event("c2") is None
    assert len([call for call in service.events_api.calls if call[0] == "insert"]) == 1


def test_decline_cancels_without_creating(tmp_path):
    agent, db, service = _agent(tmp_path, engine=FakeEngine(json_replies=[MODEL_DRAFT]))
    first = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    result = agent.handle(AgentRequest(message="no", conversation_id="c1"))
    assert result.metadata["cancelled"] is True
    assert service.events_api.calls == []
    assert db.get_pending_event(first.metadata["pending_id"])["status"] == "cancelled"


def test_yes_with_extra_words_does_not_create(tmp_path):
    agent, db, service = _agent(tmp_path, engine=FakeEngine(json_replies=[MODEL_DRAFT]))
    first = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    result = agent.handle(AgentRequest(message="yes but make it 4 PM", conversation_id="c1"))
    assert result.metadata["requires_confirmation"] is True
    assert service.events_api.calls == []
    assert db.get_pending_event(first.metadata["pending_id"])["status"] == "pending"


def test_unrelated_message_keeps_the_pending_event(tmp_path):
    agent, db, service = _agent(tmp_path, engine=FakeEngine(json_replies=[MODEL_DRAFT]))
    agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    result = agent.handle(AgentRequest(message="what is the weather", conversation_id="c1"))
    assert "waiting for confirmation" in result.answer
    assert service.events_api.calls == []
    assert db.open_pending_event("c1") is not None


def test_expired_pending_event_is_refused(tmp_path):
    clock = [NOW]
    engine = FakeEngine(json_replies=[MODEL_DRAFT])
    agent, db, _ = _agent(tmp_path, engine=engine, clock=lambda: clock[0])
    first = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    clock[0] = NOW + timedelta(minutes=31)
    result = agent.handle(AgentRequest(message="yes", conversation_id="c1"))
    assert result.metadata["expired"] is True
    assert result.metadata["created"] is False
    assert db.get_pending_event(first.metadata["pending_id"])["status"] == "expired"


def test_api_failure_releases_the_pending_event(tmp_path):
    engine = FakeEngine(json_replies=[MODEL_DRAFT])
    agent, db, _ = _agent(tmp_path, engine=engine, errors={"insert": FakeHttpError(500)})
    first = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 3 PM", conversation_id="c1"))
    with pytest.raises(MayaError) as excinfo:
        agent.handle(AgentRequest(message="yes", conversation_id="c1"))
    assert "unavailable" in excinfo.value.message
    assert db.get_pending_event(first.metadata["pending_id"])["status"] == "pending"


def test_rule_fallback_when_the_model_is_not_configured(tmp_path):
    agent, db, _ = _agent(tmp_path, engine=FakeEngine(is_configured=False))
    result = agent.handle(AgentRequest(message="Schedule a meeting tomorrow at 10 AM", conversation_id="c1"))
    assert result.metadata["requires_confirmation"] is True
    assert result.metadata["draft"]["start_time"] == "10:00"
    assert db.open_pending_event("c1") is not None


def test_incomplete_request_asks_for_details_and_stores_nothing(tmp_path):
    agent, db, _ = _agent(tmp_path, engine=FakeEngine(is_configured=False))
    with pytest.raises(MayaError) as excinfo:
        agent.handle(AgentRequest(message="Schedule a meeting tomorrow", conversation_id="c1"))
    assert "start time" in excinfo.value.message
    assert db.open_pending_event("c1") is None


def test_agent_refuses_to_delete_or_change_an_event(tmp_path):
    for message in (
        "Delete my 9 AM meeting",
        "Cancel my dentist appointment",
        "Reschedule the standup to 5 PM",
        "Update the Project Review event",
    ):
        agent, _, service = _agent(tmp_path)
        result = agent.handle(AgentRequest(message=message))
        assert result.answer == READ_ONLY_REFUSAL
        assert result.metadata["read_only"] is True
        assert service.events_api.calls == []


def test_agent_without_a_connection_asks_to_connect(tmp_path):
    agent = CalendarAgent(
        FakeEngine(),
        CalendarClient(Settings(google_timezone="UTC")),
        Database(tmp_path / "c.db"),
        Settings(google_timezone="UTC"),
    )
    result = agent.handle(AgentRequest(message="What is on today?"))
    assert "not configured" in result.answer
    assert result.metadata["connected"] is False


# -- helpers ------------------------------------------------------------
def test_detect_intent():
    assert detect_intent("Schedule a meeting tomorrow at 10 AM") == "create"
    assert detect_intent("What meetings do I have today?") == "today"
    assert detect_intent("Show my upcoming events") == "upcoming"
    assert detect_intent("When is my first meeting?") == "question"


def test_days_ahead():
    assert days_ahead("show events for the next 3 days") == 3
    assert days_ahead("show events") == 7
    assert days_ahead("next 900 days") == 365


def test_format_events_handles_an_empty_list():
    assert "No events found" in format_events([], "Today", TZ)
    event = CalendarEvent(id="e1", title="Call", start="2026-12-14T10:00:00+05:30")
    assert "Call" in format_events([event], "Today", TZ)


# -- routes -------------------------------------------------------------
class _AuthStub:
    def status(self, service: str) -> dict:
        return {"service": service, "configured": True, "connected": True, "reason": "", "scopes": []}


def _use_fake_calendar(services, items=None, errors=None):
    service = FakeService(items, errors)
    services.google_auth = _AuthStub()
    services.calendar = CalendarClient(Settings(google_timezone="UTC"), service=service)
    return service


def test_calendar_route_lists_today(client, services):
    _use_fake_calendar(services, [_event()])
    body = client.get("/api/calendar/today").json()
    assert body["count"] == 1
    assert body["events"][0]["title"] == "Standup"
    assert body["timezone"]


def test_calendar_route_lists_upcoming(client, services):
    _use_fake_calendar(services, [_event()])
    body = client.get("/api/calendar/upcoming?days=3&limit=4").json()
    assert body["days"] == 3
    assert body["count"] == 1


def test_calendar_route_rejects_bad_ranges(client, services):
    _use_fake_calendar(services)
    assert client.get("/api/calendar/upcoming?days=0").status_code == 422
    assert client.get("/api/calendar/upcoming?days=400").status_code == 422


def test_calendar_draft_then_confirm(client, services):
    service = _use_fake_calendar(services)
    draft = client.post(
        "/api/calendar/draft", json={"message": "Schedule a meeting tomorrow at 10 AM"}
    )
    assert draft.status_code == 200, draft.text
    body = draft.json()
    assert body["requires_confirmation"] is True
    assert body["pending_id"]
    assert not [call for call in service.events_api.calls if call[0] == "insert"]

    confirmed = client.post("/api/calendar/confirm", json={"pending_id": body["pending_id"]})
    assert confirmed.status_code == 200
    created = confirmed.json()
    assert created["created"] is True
    assert created["event"]["id"] == "evt-new"

    again = client.post("/api/calendar/confirm", json={"pending_id": body["pending_id"]}).json()
    assert again["created"] is False
    assert again["duplicate"] is True
    assert len([call for call in service.events_api.calls if call[0] == "insert"]) == 1


def test_calendar_cancel_route(client, services):
    _use_fake_calendar(services)
    pending = client.post(
        "/api/calendar/draft", json={"message": "Schedule a meeting tomorrow at 10 AM"}
    ).json()
    body = client.post("/api/calendar/cancel", json={"pending_id": pending["pending_id"]}).json()
    assert body["cancelled"] is True
    assert body["created"] is False


def test_calendar_confirm_unknown_id_is_404(client, services):
    _use_fake_calendar(services)
    response = client.post("/api/calendar/confirm", json={"pending_id": "missing"})
    assert response.status_code == 404


def test_calendar_has_no_update_or_delete_route(client, services):
    _use_fake_calendar(services)
    for method in ("delete", "patch", "put"):
        response = client.request(method.upper(), "/api/calendar/events/e1")
        assert response.status_code in (404, 405)


def test_calendar_route_reports_not_configured(client):
    response = client.get("/api/calendar/today")
    assert response.status_code == 503
    assert "GOOGLE_CREDENTIALS_FILE" in response.json()["error"]


def test_calendar_route_reports_api_failure(client, services):
    _use_fake_calendar(services, errors={"list": FakeHttpError(429)})
    response = client.get("/api/calendar/today")
    assert response.status_code == 429
    assert "rate limit" in response.json()["error"]
