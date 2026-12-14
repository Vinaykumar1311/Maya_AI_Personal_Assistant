"""Google Calendar Agent: read the schedule and create events after a confirmation.

Safety rules enforced here:

- the model only proposes event details; it can never confirm or create;
- an event is created only after an explicit yes from the user;
- a second confirmation cannot create a second event;
- delete, cancel, update and reschedule of existing events are refused.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.config import Settings
from app.core.errors import LLMError, MayaError
from app.core.prompts import CALENDAR_ANSWER, CALENDAR_CREATE
from app.integrations.calendar_api import CalendarClient, CalendarEvent, resolve_timezone, now_local
from app.storage.db import Database

logger = logging.getLogger(__name__)

PENDING_TTL_MINUTES = 30
DEFAULT_DURATION_MINUTES = 60
MAX_TITLE_CHARS = 200
MAX_DAYS = 365

_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_WEEKDAY_INDEX = {name.lower(): index for index, name in enumerate(_WEEKDAYS)}

_CONFIRM = re.compile(
    r"^\s*(?:yes|yeah|yep|yup|confirm|confirmed|create it|go ahead|do it|ok|okay|sure"
    r"|proceed|please do|create the event)\s*[.!]*\s*$",
    re.IGNORECASE,
)
_DECLINE = re.compile(
    r"^\s*(?:no|nope|nah|cancel|discard|stop|don'?t|do not|cancel it)\s*[.!]*\s*$",
    re.IGNORECASE,
)
_CREATE_INTENT = re.compile(
    r"\b(?:schedule|book|create|add|set up|arrange|plan|put)\b"
    r"[^.?]{0,60}\b(?:event|meeting|appointment|call|sync|standup|reminder|session)\b"
    r"|\bnew event\b|\bcreate an event\b",
    re.IGNORECASE,
)
_FORBIDDEN = re.compile(
    r"\b(?:delete|remove|cancel|modify|update|reschedule|edit|move)\b[^.]{0,40}"
    r"\b(?:event|meeting|appointment|calendar|schedule|standup|sync|call)\b"
    r"|\b(?:event|meeting|appointment|standup|sync|call)\b[^.]{0,40}"
    r"\b(?:delete|remove|cancel|modify|update|reschedule|edited?)\b",
    re.IGNORECASE,
)
_TODAY_INTENT = re.compile(r"\b(?:today|tonight|this morning|this afternoon|this evening)\b", re.IGNORECASE)
_UPCOMING_INTENT = re.compile(
    r"\b(?:upcoming|next|this week|tomorrow|calendar|events?|meetings?|appointments?"
    r"|schedule|agenda|busy|free)\b",
    re.IGNORECASE,
)
_QUESTION_START = re.compile(
    r"^\s*(?:what|which|who|when|where|why|how|do|does|did|is|are|am|any)\b", re.IGNORECASE
)
_DAYS_AHEAD = re.compile(r"\b(?:next|coming|in the next)\s+(\d{1,3})\s+days?\b", re.IGNORECASE)

_TIME_TOKEN = r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?"
_START_TIME = re.compile(rf"\b(?:at|from)\s+{_TIME_TOKEN}\b", re.IGNORECASE)
_END_TIME = re.compile(rf"\b(?:to|until|till|–|-)\s+{_TIME_TOKEN}\b", re.IGNORECASE)
_DURATION = re.compile(
    r"\bfor\s+(?:about\s+)?(?P<value>\d{1,3}|one|two|three|four|five|six|seven|eight"
    r"|nine|ten|half an?|an|a)\s*(?P<unit>hours?|hrs?|minutes?|mins?)\b",
    re.IGNORECASE,
)
_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "an": 1, "a": 1, "half": 0.5,
}
_QUOTED_TITLE = re.compile(
    r"(?:called|titled|named)\s+[\"“](?P<title>[^\"”]{1,200})[\"”]", re.IGNORECASE
)
_PLAIN_TITLE = re.compile(
    r"(?:called|titled|named)\s+(?P<title>[^,.;\n]+?)"
    r"(?:\s+(?:on|at|tomorrow|today|tonight|next|this|from|for)\b|$)",
    re.IGNORECASE,
)
_WITH_TITLE = re.compile(
    r"\b(?:meeting|call|sync|standup|1:1)\s+with\s+(?P<who>[^,.;\n]+?)"
    r"(?:\s+(?:on|at|tomorrow|today|tonight|next|this|from|for)\b|$)",
    re.IGNORECASE,
)
_LOCATION_LABEL = re.compile(r"\b(?:location|place)\s*[:\-]\s*(?P<loc>[^,.;\n]{2,80})", re.IGNORECASE)
_LOCATION_ROOM = re.compile(
    r"\b(?:in|at)\s+(?:the\s+)?(?P<loc>[\w .'-]{2,40}?)\s+"
    r"(?:room|hall|office|building|floor|conference)\b",
    re.IGNORECASE,
)

READ_ONLY_REFUSAL = (
    "Maya can read your calendar and create events. It cannot delete, cancel or "
    "change an existing event. Please make that change in Google Calendar."
)


@dataclass
class EventDraft:
    """Validated event details that wait for a confirmation."""

    title: str
    date: str
    start_time: str
    end_time: str
    timezone: str
    start: str
    end: str
    location: str = ""
    description: str = ""
    fingerprint: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "title": self.title,
            "date": self.date,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "timezone": self.timezone,
            "start": self.start,
            "end": self.end,
            "location": self.location,
            "description": self.description,
            "fingerprint": self.fingerprint,
        }

    def confirmation(self) -> str:
        lines = [
            "**New event — please confirm**",
            "",
            f"- **Title:** {self.title}",
            f"- **Date:** {_pretty_date(date.fromisoformat(self.date))}",
            f"- **Time:** {self.start_time}–{self.end_time} ({self.timezone})",
        ]
        if self.location:
            lines.append(f"- **Location:** {self.location}")
        if self.description:
            lines.append(f"- **Description:** {self.description}")
        return "\n".join(lines)


# -- small helpers ------------------------------------------------------
def _pretty_date(value: date) -> str:
    return f"{_WEEKDAYS[value.weekday()]}, {value.day} {_MONTHS[value.month - 1]} {value.year}"


def _minute_of_day(value: time) -> int:
    return value.hour * 60 + value.minute


def _invalid(message: str) -> MayaError:
    return MayaError(message, kind="validation", status_code=400)


def _clock(hour: int, minute: int, meridiem: str | None) -> time | None:
    if minute > 59 or hour > 23:
        return None
    if meridiem:
        suffix = meridiem.lower().replace(".", "")
        if suffix == "pm" and hour < 12:
            hour += 12
        elif suffix == "am" and hour == 12:
            hour = 0
    if hour > 23:
        return None
    return time(hour, minute)


def _rule_date(text: str, today: date) -> date | None:
    if re.search(r"\bday after tomorrow\b", text):
        return today + timedelta(days=2)
    if re.search(r"\btomorrow\b", text):
        return today + timedelta(days=1)
    if re.search(r"\btoday\b|\btonight\b", text):
        return today
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if iso:
        try:
            return date.fromisoformat(iso.group(1))
        except ValueError:
            return None
    for name, index in _WEEKDAY_INDEX.items():
        match = re.search(rf"\b(?:next|this|on|coming)?\s*{name}\b", text)
        if match:
            delta = (index - today.weekday()) % 7 or 7
            return today + timedelta(days=delta)
    return None


def _rule_times(text: str) -> tuple[time | None, time | None, int]:
    start_match = _START_TIME.search(text)
    end_match = _END_TIME.search(text)
    start = None
    end = None
    if start_match:
        start = _clock(int(start_match.group(1)), int(start_match.group(2) or 0), start_match.group(3))
    if end_match:
        end = _clock(int(end_match.group(1)), int(end_match.group(2) or 0), end_match.group(3))
    duration = 0
    duration_match = _DURATION.search(text)
    if duration_match:
        raw = duration_match.group("value").lower()
        amount = float(_WORD_NUMBERS.get(raw, 0))
        if amount == 0 and raw.isdigit():
            amount = float(raw)
        unit = duration_match.group("unit").lower()
        duration = int(amount * (60 if unit.startswith("h") else 1))
    return start, end, duration


def _rule_title(message: str) -> tuple[str, str]:
    quoted = _QUOTED_TITLE.search(message) or _PLAIN_TITLE.search(message)
    title = quoted.group("title").strip(" .,!?\"'") if quoted else ""
    if not title:
        with_who = _WITH_TITLE.search(message)
        if with_who:
            who = " ".join(with_who.group("who").split()).strip(" .,!?")
            if who:
                title = f"Meeting with {who}"
    if not title:
        if re.search(r"\b(?:meeting|appointment|call|sync|standup|session)\b", message, re.IGNORECASE):
            title = "Meeting"
        elif re.search(r"\bevent\b", message, re.IGNORECASE):
            title = "Event"
    location = ""
    label = _LOCATION_LABEL.search(message)
    if label:
        location = label.group("loc").strip(" .,!?")
    else:
        room = _LOCATION_ROOM.search(message)
        if room:
            location = room.group("loc").strip(" .,!?")
    return title[:MAX_TITLE_CHARS], location[:300]


def rule_draft(message: str, *, now: datetime, timezone_name: str) -> dict[str, Any]:
    """Read an event request without a model. Used as the safe fallback."""
    text = (message or "").strip()
    lowered = text.lower()
    day = _rule_date(lowered, now.date())
    start, end, duration = _rule_times(lowered)
    title, location = _rule_title(text)
    return {
        "title": title,
        "date": day.isoformat() if day else "",
        "start_time": start.strftime("%H:%M") if start else "",
        "end_time": end.strftime("%H:%M") if end else "",
        "duration_minutes": duration,
        "location": location,
        "description": "",
        "timezone": timezone_name,
    }


def validate_draft(data: dict[str, Any], *, timezone_name: str, now: datetime) -> EventDraft:
    """Check every field, build real datetimes and a duplicate fingerprint."""
    if not isinstance(data, dict):
        raise _invalid("I could not read the event details. Please say the request again.")

    title = " ".join(str(data.get("title") or "").split())[:MAX_TITLE_CHARS]
    if not title:
        title = "Meeting"

    date_text = str(data.get("date") or "").strip()
    if not date_text:
        raise _invalid("I need a date for the event. Say, for example: tomorrow at 10 AM.")
    try:
        day = date.fromisoformat(date_text)
    except ValueError as exc:
        raise _invalid("That date is not valid. Use a date such as 2026-12-20.") from exc

    tz_name = str(data.get("timezone") or timezone_name or "UTC").strip()
    try:
        tz = resolve_timezone(tz_name)
    except MayaError as exc:
        raise _invalid(exc.message) from exc
    tz_name = str(tz)

    start_text = str(data.get("start_time") or "").strip()
    if not start_text:
        raise _invalid("I need a start time. Say, for example: at 10 AM.")
    try:
        start_clock = time.fromisoformat(start_text)
    except ValueError as exc:
        raise _invalid("That start time is not valid. Use a time such as 10:00 or 15:30.") from exc

    start_dt = datetime.combine(day, start_clock, tzinfo=tz)

    end_clock: time | None = None
    end_text = str(data.get("end_time") or "").strip()
    if end_text:
        try:
            end_clock = time.fromisoformat(end_text)
        except ValueError as exc:
            raise _invalid("That end time is not valid. Use a time such as 11:00 or 16:30.") from exc
        if _minute_of_day(end_clock) <= _minute_of_day(start_clock):
            raise _invalid("The end time must be after the start time.")
        end_dt = datetime.combine(day, end_clock, tzinfo=tz)
    else:
        duration = data.get("duration_minutes") or 0
        try:
            minutes = int(duration)
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            minutes = DEFAULT_DURATION_MINUTES
        end_dt = start_dt + timedelta(minutes=min(minutes, 24 * 60))
        end_clock = end_dt.timetz().replace(tzinfo=None)

    if start_dt < now - timedelta(minutes=1):
        raise _invalid("That start time has already passed. Give a future date and time.")
    if start_dt > now + timedelta(days=730):
        raise _invalid("That date is too far ahead. Choose a date within the next two years.")

    location = " ".join(str(data.get("location") or "").split())[:300]
    description = " ".join(str(data.get("description") or "").split())[:1000]
    start_iso = start_dt.isoformat(timespec="seconds")
    end_iso = end_dt.isoformat(timespec="seconds")
    fingerprint = hashlib.sha256(
        f"{title.casefold()}|{start_iso}|{end_iso}".encode("utf-8")
    ).hexdigest()[:32]
    return EventDraft(
        title=title,
        date=day.isoformat(),
        start_time=start_clock.strftime("%H:%M"),
        end_time=(end_clock or time(0, 0)).strftime("%H:%M"),
        timezone=tz_name,
        start=start_iso,
        end=end_iso,
        location=location,
        description=description,
        fingerprint=fingerprint,
    )


def _local_time(value: str, tz) -> str:
    """Local start or end of one ISO value, or '' for all-day events."""
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return ""
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(tz)
    return parsed.strftime("%H:%M")


def format_event(event: CalendarEvent, tz) -> str:
    if event.all_day:
        line = f"**{event.title}** — all day"
    else:
        start = _local_time(event.start, tz)
        end = _local_time(event.end, tz)
        if start and end:
            line = f"{start}–{end} · **{event.title}**"
        elif start:
            line = f"{start} · **{event.title}**"
        else:
            line = f"**{event.title}**"
    if event.location:
        line += f" · {event.location}"
    return line


def format_events(events: list[CalendarEvent], heading: str, tz) -> str:
    lines = [f"**{heading}**", ""]
    if not events:
        lines.append("No events found.")
        return "\n".join(lines).strip()
    for event in events:
        lines.append(f"- {format_event(event, tz)}")
    return "\n".join(lines).strip()


def detect_intent(message: str) -> str:
    """Return one of: create, today, upcoming, question."""
    text = (message or "").strip()
    if _CREATE_INTENT.search(text):
        return "create"
    if _TODAY_INTENT.search(text):
        return "today"
    if text.endswith("?") or _QUESTION_START.match(text):
        return "question"
    if _UPCOMING_INTENT.search(text):
        return "upcoming"
    return "today"


def days_ahead(message: str, default: int = 7) -> int:
    match = _DAYS_AHEAD.search(message or "")
    if match:
        return max(1, min(int(match.group(1)), MAX_DAYS))
    return default


class CalendarAgent(BaseAgent):
    agent_id = "calendar"
    label = "Calendar Assistant"
    description = "Reads the schedule and creates events after your confirmation."

    def __init__(
        self,
        engine,
        calendar: CalendarClient,
        db: Database,
        settings: Settings,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(engine)
        self.calendar = calendar
        self.db = db
        self.settings = settings
        self._clock = clock

    # -- time and status -------------------------------------------------
    @property
    def timezone(self):
        return resolve_timezone(self.settings.google_timezone)

    def _now(self) -> datetime:
        return self._clock() if self._clock is not None else now_local(self.timezone)

    def available(self) -> tuple[bool, str]:
        return self.calendar.available()

    # -- main entry ------------------------------------------------------
    def handle(self, request: AgentRequest) -> AgentResult:
        pending = (
            self.db.open_pending_event(request.conversation_id)
            if request.conversation_id
            else None
        )
        if pending is not None and self._expired(pending):
            self.db.finish_pending_event(pending["id"], status="expired")
            return self._result(
                self.agent_id,
                "That confirmation expired. Please ask for the event again.",
                metadata={"pending_id": pending["id"], "expired": True, "created": False},
            )

        text = (request.message or "").strip()
        if pending is not None:
            if _CONFIRM.match(text):
                return self._confirm(pending)
            if _DECLINE.match(text):
                return self._decline(pending)
            if not _CREATE_INTENT.search(text):
                return self._result(
                    self.agent_id,
                    self._pending_question(pending),
                    metadata={
                        "pending_id": pending["id"],
                        "draft": pending["draft"],
                        "requires_confirmation": True,
                    },
                )

        if _FORBIDDEN.search(text):
            return self._result(
                self.agent_id,
                READ_ONLY_REFUSAL,
                metadata={"refused": "change", "read_only": True},
            )

        ready, reason = self.available()
        if not ready:
            return self._result(self.agent_id, reason, metadata={"connected": False})

        intent = detect_intent(text)
        if intent == "create":
            return self.prepare(text, request.conversation_id)
        if intent == "today":
            return self._today()
        if intent == "upcoming":
            return self._upcoming(days_ahead(text))
        return self._question(text)

    # -- read ------------------------------------------------------------
    def _today(self) -> AgentResult:
        events = self.calendar.today()
        tz = self.timezone
        heading = f"Today — {_pretty_date(self._now().date())} ({tz})"
        return self._result(
            self.agent_id,
            format_events(events, heading, tz),
            metadata={
                "intent": "today",
                "timezone": str(tz),
                "events": [event.as_dict() for event in events],
                "result_count": len(events),
            },
        )

    def _upcoming(self, days: int) -> AgentResult:
        events = self.calendar.upcoming(days=days, limit=20)
        tz = self.timezone
        heading = f"Upcoming — the next {days} day(s)"
        return self._result(
            self.agent_id,
            format_events(events, heading, tz),
            metadata={
                "intent": "upcoming",
                "days": days,
                "timezone": str(tz),
                "events": [event.as_dict() for event in events],
                "result_count": len(events),
            },
        )

    def _question(self, message: str) -> AgentResult:
        events = self.calendar.upcoming(days=7, limit=20)
        tz = self.timezone
        payload = [
            {
                "title": event.title,
                "start": event.start,
                "end": event.end,
                "all_day": event.all_day,
                "location": event.location,
            }
            for event in events
        ]
        answer = ""
        if self.engine.configured():
            try:
                response = self.generate(
                    system=CALENDAR_ANSWER,
                    prompt=(
                        f"Question: {message}\n"
                        f"Timezone: {tz}\n"
                        f"Events in the next 7 days (JSON):\n{json.dumps(payload, ensure_ascii=False)}\n\n"
                        "Answer using only these events."
                    ),
                    temperature=0.2,
                )
                answer = response.text.strip()
            except LLMError:
                answer = ""
        if not answer:
            answer = format_events(events, "Upcoming — the next 7 days", tz)
        return self._result(
            self.agent_id,
            answer,
            metadata={
                "intent": "question",
                "timezone": str(tz),
                "events": [event.as_dict() for event in events],
                "result_count": len(events),
            },
            sources=[event.title for event in events],
        )

    # -- create ---------------------------------------------------------
    def prepare(self, message: str, conversation_id: str = "") -> AgentResult:
        """Extract details, save a pending event, ask for a confirmation."""
        now = self._now()
        tz_name = str(self.timezone)
        draft = self._extract(message, now=now, timezone_name=tz_name)

        existing = self.db.find_created_event(draft.fingerprint)
        if existing is not None:
            return self._already_created(existing)

        pending = self.db.create_pending_event(
            conversation_id=conversation_id,
            draft=draft.as_dict(),
            fingerprint=draft.fingerprint,
            created_at=now.isoformat(timespec="seconds"),
        )
        return self._result(
            self.agent_id,
            draft.confirmation()
            + "\n\nReply **yes** to create this event, or **no** to cancel.",
            metadata={
                "intent": "create",
                "pending_id": pending["id"],
                "draft": draft.as_dict(),
                "requires_confirmation": True,
                "created": False,
            },
        )

    def _extract(self, message: str, *, now: datetime, timezone_name: str) -> EventDraft:
        fallback = rule_draft(message, now=now, timezone_name=timezone_name)
        model_data: dict[str, Any] | None = None
        if self.engine.configured():
            try:
                model_data = self.engine.json(
                    system=CALENDAR_CREATE,
                    prompt=(
                        f"Current date and time: {now.isoformat(timespec='minutes')}\n"
                        f"Timezone: {timezone_name}\n"
                        f"Today is {_pretty_date(now.date())}.\n"
                        f"User request: {message}\n\n"
                        "Return the event details as JSON."
                    ),
                )
            except (LLMError, MayaError):
                model_data = None

        if model_data:
            merged = dict(fallback)
            for key, value in model_data.items():
                if value not in (None, "", 0):
                    merged[key] = value
            if not merged.get("timezone"):
                merged["timezone"] = timezone_name
            try:
                return validate_draft(merged, timezone_name=timezone_name, now=now)
            except MayaError:
                pass
        return validate_draft(fallback, timezone_name=timezone_name, now=now)

    def confirm(self, pending_id: str) -> AgentResult:
        pending = self.db.get_pending_event(pending_id)
        if pending is None:
            raise MayaError("That event request was not found. Ask for it again.", kind="not_found", status_code=404)
        return self._confirm(pending)

    def _confirm(self, pending: dict[str, Any]) -> AgentResult:
        if self._expired(pending):
            self.db.finish_pending_event(pending["id"], status="expired")
            return self._result(
                self.agent_id,
                "That confirmation expired. Please ask for the event again.",
                metadata={"pending_id": pending["id"], "expired": True, "created": False},
            )

        existing = self.db.find_created_event(pending["fingerprint"])
        if existing is not None:
            return self._already_created(existing)

        ready, reason = self.available()
        if not ready:
            return self._result(self.agent_id, reason, metadata={"connected": False, "created": False})

        claimed = self.db.claim_pending_event(pending["id"])
        if claimed is None:
            already = self.db.find_created_event(pending["fingerprint"])
            if already is not None:
                return self._already_created(already)
            return self._result(
                self.agent_id,
                "That event request is no longer waiting. Ask for it again.",
                metadata={"pending_id": pending["id"], "created": False},
            )

        draft = claimed["draft"]
        try:
            event = self.calendar.create_event(
                title=str(draft.get("title") or "Meeting"),
                start=str(draft.get("start") or ""),
                end=str(draft.get("end") or ""),
                timezone_name=str(draft.get("timezone") or self.settings.google_timezone),
                location=str(draft.get("location") or ""),
                description=str(draft.get("description") or ""),
            )
        except Exception:
            self.db.release_pending_event(pending["id"])
            raise

        self.db.finish_pending_event(
            pending["id"],
            status="created",
            event_id=event.id,
            event_link=event.html_link,
        )
        lines = [
            "**Event created**",
            "",
            f"- **Title:** {event.title}",
            f"- **Date:** {_pretty_date(date.fromisoformat(str(draft['date'])))}",
            f"- **Time:** {draft.get('start_time')}–{draft.get('end_time')} ({draft.get('timezone')})",
        ]
        if event.location:
            lines.append(f"- **Location:** {event.location}")
        if event.html_link:
            lines.append("")
            lines.append(f"[Open in Google Calendar]({event.html_link})")
        return self._result(
            self.agent_id,
            "\n".join(lines),
            sources=[event.html_link] if event.html_link else [],
            metadata={
                "intent": "create",
                "pending_id": pending["id"],
                "created": True,
                "duplicate": False,
                "event": event.as_dict(),
                "draft": draft,
            },
        )

    def cancel(self, pending_id: str) -> AgentResult:
        pending = self.db.get_pending_event(pending_id)
        if pending is None:
            raise MayaError("That event request was not found.", kind="not_found", status_code=404)
        return self._decline(pending)

    def _decline(self, pending: dict[str, Any]) -> AgentResult:
        self.db.finish_pending_event(pending["id"], status="cancelled")
        draft = pending["draft"]
        return self._result(
            self.agent_id,
            f"No event was created. The request for **{draft.get('title') or 'the event'}** "
            f"on {draft.get('date')} was cancelled.",
            metadata={"pending_id": pending["id"], "created": False, "cancelled": True},
        )

    # -- helpers ---------------------------------------------------------
    def _already_created(self, pending: dict[str, Any]) -> AgentResult:
        draft = pending["draft"]
        link = pending.get("event_link") or ""
        answer = (
            f"That event is already on your calendar: **{draft.get('title') or 'event'}** "
            f"on {draft.get('date')} at {draft.get('start_time')}."
        )
        if link:
            answer += f"\n\n[Open in Google Calendar]({link})"
        return self._result(
            self.agent_id,
            answer,
            sources=[link] if link else [],
            metadata={
                "intent": "create",
                "pending_id": pending["id"],
                "created": False,
                "duplicate": True,
                "event_id": pending.get("event_id", ""),
                "event_link": link,
                "draft": draft,
            },
        )

    def _pending_question(self, pending: dict[str, Any]) -> str:
        draft = pending["draft"]
        return (
            f"You still have an event waiting for confirmation: **{draft.get('title')}** "
            f"on {draft.get('date')} at {draft.get('start_time')}.\n\n"
            "Reply **yes** to create it or **no** to cancel."
        )

    def _expired(self, pending: dict[str, Any]) -> bool:
        try:
            created = datetime.fromisoformat(str(pending.get("created_at")))
        except ValueError:
            return True
        return created < self._now() - timedelta(minutes=PENDING_TTL_MINUTES)
