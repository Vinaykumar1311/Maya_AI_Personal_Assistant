"""Google Calendar client: read events and create events.

Only ``events.list`` and ``events.insert`` are used. This module has no update,
patch, move, delete or cancel call, and it never touches another account: every
call uses ``calendarId="primary"`` for the connected user.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import Settings
from app.core.errors import ConfigError, ToolError
from app.integrations.google_auth import GoogleAuth, GoogleAuthError

logger = logging.getLogger(__name__)

MAX_DAYS = 365
MAX_EVENTS = 50
DEFAULT_DAYS = 7
MAX_DESCRIPTION_CHARS = 2000


def resolve_timezone(name: str) -> ZoneInfo:
    """Read an IANA timezone name and explain a bad one."""
    value = (name or "UTC").strip() or "UTC"
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise ConfigError(
            f"Unknown timezone '{value}'. Use an IANA name such as Asia/Kolkata."
        ) from exc


def now_local(tz: ZoneInfo) -> datetime:
    return datetime.now(tz)


def day_bounds(day: date, tz: ZoneInfo) -> tuple[str, str]:
    """Start and end of one local day, as RFC 3339 strings."""
    start = datetime.combine(day, time(0, 0), tzinfo=tz)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()


@dataclass
class CalendarEvent:
    id: str
    title: str = "(no title)"
    start: str = ""
    end: str = ""
    all_day: bool = False
    location: str = ""
    description: str = ""
    html_link: str = ""
    status: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "start": self.start,
            "end": self.end,
            "all_day": self.all_day,
            "location": self.location,
            "description": self.description,
            "html_link": self.html_link,
            "status": self.status,
        }


def parse_event(event: dict[str, Any]) -> CalendarEvent:
    """Build a :class:`CalendarEvent` from one Google Calendar event."""
    if not isinstance(event, dict):
        raise ValueError("A calendar event must be an object.")
    start_block = event.get("start") if isinstance(event.get("start"), dict) else {}
    end_block = event.get("end") if isinstance(event.get("end"), dict) else {}
    all_day = "date" in start_block and "dateTime" not in start_block
    start = str(start_block.get("dateTime") or start_block.get("date") or "")
    end = str(end_block.get("dateTime") or end_block.get("date") or "")
    description = str(event.get("description") or "").strip()
    if len(description) > MAX_DESCRIPTION_CHARS:
        description = description[:MAX_DESCRIPTION_CHARS].rstrip() + "…"
    return CalendarEvent(
        id=str(event.get("id") or ""),
        title=str(event.get("summary") or "").strip() or "(no title)",
        start=start,
        end=end,
        all_day=all_day,
        location=str(event.get("location") or "").strip()[:300],
        description=description,
        html_link=str(event.get("htmlLink") or ""),
        status=str(event.get("status") or ""),
        raw=event,
    )


class CalendarClient:
    """Read and create events on the connected user's primary calendar."""

    def __init__(
        self,
        settings: Settings | None = None,
        auth: GoogleAuth | None = None,
        service: Any | None = None,
    ) -> None:
        from app.core.config import get_settings

        self.settings = settings or get_settings()
        self.auth = auth
        self._service = service

    # -- availability ---------------------------------------------------
    @property
    def timezone(self) -> ZoneInfo:
        return resolve_timezone(self.settings.google_timezone)

    def available(self) -> tuple[bool, str]:
        if self._service is not None:
            return True, ""
        if self.auth is None:
            return False, "Google authorization is not configured."
        status = self.auth.status("calendar")
        if not status["configured"]:
            return False, status["reason"]
        if not status["connected"]:
            return False, "Google Calendar is not connected. Use the Connect Google account button."
        return True, ""

    def _api(self) -> Any:
        if self._service is not None:
            return self._service
        if self.auth is None:
            raise ConfigError("Google authorization is not configured.")
        credentials = self.auth.credentials("calendar")
        try:
            from googleapiclient.discovery import build

            self._service = build(
                "calendar", "v3", credentials=credentials, cache_discovery=False
            )
        except Exception as exc:
            logger.warning("Calendar client could not start (%s)", type(exc).__name__)
            raise ToolError("Maya could not open the Google Calendar client. Try again.") from exc
        return self._service

    # -- reads ----------------------------------------------------------
    def today(self) -> list[CalendarEvent]:
        tz = self.timezone
        start, end = day_bounds(now_local(tz).date(), tz)
        return self._list(start, end, MAX_EVENTS, tz)

    def upcoming(self, days: int = DEFAULT_DAYS, limit: int = MAX_EVENTS) -> list[CalendarEvent]:
        count = max(1, min(int(days or DEFAULT_DAYS), MAX_DAYS))
        size = max(1, min(int(limit or MAX_EVENTS), MAX_EVENTS))
        tz = self.timezone
        start = now_local(tz)
        end = start + timedelta(days=count)
        return self._list(start.isoformat(), end.isoformat(), size, tz)

    def _list(self, time_min: str, time_max: str, limit: int, tz: ZoneInfo) -> list[CalendarEvent]:
        listing = self._execute(
            self._api()
            .events()
            .list(
                calendarId="primary",
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
                maxResults=limit,
                timeZone=str(tz),
            )
        )
        if not isinstance(listing, dict):
            raise ToolError("Google Calendar returned unreadable data.")
        events: list[CalendarEvent] = []
        for item in listing.get("items") or []:
            try:
                events.append(parse_event(item))
            except Exception as exc:  # one broken event must not hide the others
                logger.warning("Calendar event could not be read (%s)", type(exc).__name__)
        return [event for event in events if event.id]

    # -- create ---------------------------------------------------------
    def create_event(
        self,
        *,
        title: str,
        start: str,
        end: str,
        timezone_name: str,
        location: str = "",
        description: str = "",
    ) -> CalendarEvent:
        body: dict[str, Any] = {
            "summary": title,
            "start": {"dateTime": start, "timeZone": timezone_name},
            "end": {"dateTime": end, "timeZone": timezone_name},
        }
        if location:
            body["location"] = location
        if description:
            body["description"] = description
        created = self._execute(
            self._api().events().insert(
                calendarId="primary", body=body, sendUpdates="none"
            )
        )
        if not isinstance(created, dict):
            raise ToolError("Google Calendar returned unreadable data for the new event.")
        return parse_event(created)

    # -- internals ------------------------------------------------------
    @staticmethod
    def _execute(request: Any) -> dict[str, Any]:
        try:
            result = request.execute()
        except Exception as exc:
            status = _http_status(exc)
            if status is None:
                logger.warning("Calendar request failed (%s)", type(exc).__name__)
                raise ToolError(
                    "Google Calendar is not reachable from this machine. Check the network."
                ) from exc
            if status == 401:
                raise GoogleAuthError(
                    "Google Calendar access expired or was revoked. Connect the account again.",
                    status_code=401,
                ) from exc
            if status == 404:
                raise ToolError(
                    "That calendar was not found in the connected account.", status_code=404
                ) from exc
            if status == 429 or (status == 403 and "ratelimit" in str(exc).lower().replace(" ", "")):
                raise ToolError(
                    "Google Calendar rate limit was reached. Try again in a minute.",
                    status_code=429,
                ) from exc
            if status == 403:
                raise ToolError(
                    "Google Calendar refused the request. Check that the Calendar API is "
                    "enabled and that the calendar.events access was granted.",
                    status_code=403,
                ) from exc
            if status >= 500:
                raise ToolError("Google Calendar is unavailable right now. Try again later.") from exc
            detail = str(exc)[:300]
            logger.warning("Calendar request failed with HTTP %s: %s", status, detail)
            raise ToolError(f"Google Calendar returned HTTP {status}: {detail}") from exc
        return result if isinstance(result, dict) else {}


def _http_status(exc: Exception) -> int | None:
    response = getattr(exc, "resp", None)
    status = getattr(response, "status", None)
    if isinstance(status, int):
        return status
    if isinstance(status, str) and status.isdigit():
        return int(status)
    return None
