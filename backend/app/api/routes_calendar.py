"""Google Calendar routes: read the schedule, draft an event, confirm it.

There is no update or delete route, because Maya cannot change an existing event.
A draft changes nothing in Google: it is saved in SQLite until the user confirms.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.agents.calendar_agent import CalendarAgent
from app.api.schemas import CalendarConfirmRequest, CalendarDraftRequest
from app.deps import get_services
from app.integrations.calendar_api import MAX_DAYS, MAX_EVENTS
from app.integrations.google_auth import GoogleAuthError

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


def _client():
    services = get_services()
    status = services.google_auth.status("calendar")
    if not status["configured"]:
        raise GoogleAuthError(status["reason"])
    if not status["connected"]:
        raise GoogleAuthError(
            "Google Calendar is not connected. Use the Connect Google account button.",
            status_code=401,
        )
    return services.calendar


def _agent() -> CalendarAgent:
    services = get_services()
    _client()
    return CalendarAgent(
        services.engine,
        services.calendar,
        services.db,
        services.settings,
    )


@router.get("/today")
def calendar_today() -> dict:
    client = _client()
    events = client.today()
    return {
        "timezone": str(client.timezone),
        "count": len(events),
        "events": [event.as_dict() for event in events],
    }


@router.get("/upcoming")
def calendar_upcoming(
    days: int = Query(default=7, ge=1, le=MAX_DAYS),
    limit: int = Query(default=20, ge=1, le=MAX_EVENTS),
) -> dict:
    client = _client()
    events = client.upcoming(days=days, limit=limit)
    return {
        "timezone": str(client.timezone),
        "days": days,
        "count": len(events),
        "events": [event.as_dict() for event in events],
    }


@router.post("/draft")
def calendar_draft(body: CalendarDraftRequest) -> dict:
    agent = _agent()
    result = agent.prepare(body.message, body.conversation_id or "")
    return {
        "answer": result.answer,
        "requires_confirmation": True,
        "pending_id": result.metadata.get("pending_id", ""),
        "draft": result.metadata.get("draft", {}),
        "duplicate": bool(result.metadata.get("duplicate")),
    }


@router.post("/confirm")
def calendar_confirm(body: CalendarConfirmRequest) -> dict:
    agent = _agent()
    result = agent.confirm(body.pending_id)
    return {
        "answer": result.answer,
        "created": bool(result.metadata.get("created")),
        "duplicate": bool(result.metadata.get("duplicate")),
        "expired": bool(result.metadata.get("expired")),
        "event": result.metadata.get("event"),
    }


@router.post("/cancel")
def calendar_cancel(body: CalendarConfirmRequest) -> dict:
    agent = _agent()
    result = agent.cancel(body.pending_id)
    return {
        "answer": result.answer,
        "cancelled": bool(result.metadata.get("cancelled")),
        "created": False,
    }
