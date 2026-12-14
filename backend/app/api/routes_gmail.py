"""Gmail read-only routes.

The frontend uses these to show the inbox. No route can change an email.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.deps import get_services
from app.integrations.google_auth import GoogleAuthError
from app.integrations.gmail_api import MAX_RESULTS

router = APIRouter(prefix="/api/gmail", tags=["gmail"])


def _client():
    services = get_services()
    status = services.google_auth.status("gmail")
    if not status["configured"]:
        raise GoogleAuthError(status["reason"])
    if not status["connected"]:
        raise GoogleAuthError(
            "Gmail is not connected. Use the Connect Google account button.", status_code=401
        )
    return services.gmail


@router.get("/messages")
def gmail_messages(
    query: str = Query(default="", max_length=200),
    limit: int = Query(default=5, ge=1, le=MAX_RESULTS),
) -> dict:
    """Latest email, or a search when a query is given."""
    client = _client()
    clean = " ".join(query.split())
    records = client.search(clean, limit) if clean else client.latest(limit)
    return {
        "query": clean,
        "count": len(records),
        "emails": [record.as_dict() for record in records],
    }


@router.get("/messages/{message_id}")
def gmail_message(message_id: str) -> dict:
    """One email with its readable body."""
    client = _client()
    return {"email": client.get(message_id).as_dict()}
