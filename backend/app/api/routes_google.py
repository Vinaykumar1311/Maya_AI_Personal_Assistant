"""Google OAuth routes.

The browser visits the consent screen, returns to the callback, and the token
stays on the server. No route returns a token, a client secret or a refresh token.
"""

from __future__ import annotations

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.api.schemas import GoogleServiceRequest
from app.core.errors import MayaError
from app.deps import get_services

router = APIRouter(prefix="/api/google", tags=["google"])
# An existing Google web client may have a redirect URI registered on another
# path. Google matches the redirect URI exactly, so that path is served too.
alias_router = APIRouter(include_in_schema=False)
ALIAS_CALLBACK_PATH = "/api/integrations/auth/callback"


def _page(title: str, message: str, *, ok: bool, status_code: int = 200) -> HTMLResponse:
    color = "#6ee7b7" if ok else "#fcd34d"
    html = f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>{escape(title)}</title></head>
<body style="margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0b0f14;font-family:system-ui,-apple-system,sans-serif">
  <div style="max-width:32rem;margin:1rem;padding:1.75rem;border:1px solid #1f2937;border-radius:1rem;background:#111827">
    <h1 style="margin:0 0 .5rem;font-size:1.125rem;color:{color}">{escape(title)}</h1>
    <p style="margin:0;font-size:.875rem;line-height:1.6;color:#cbd5e1">{escape(message)}</p>
    <p style="margin:1rem 0 0;font-size:.75rem;color:#94a3b8">You can close this tab and return to Maya.</p>
  </div>
</body>
</html>"""
    return HTMLResponse(content=html, status_code=status_code)


@router.get("/status")
def google_status() -> dict:
    """Connection state per service. Never includes a token."""
    return get_services().google_auth.status_all()


@router.post("/connect")
def google_connect(body: GoogleServiceRequest) -> dict:
    """Return the Google consent URL for one service."""
    return get_services().google_auth.start(body.service)


@router.post("/disconnect")
def google_disconnect(body: GoogleServiceRequest) -> dict:
    """Forget the saved token for one service."""
    return get_services().google_auth.disconnect(body.service)


def google_callback(state: str = "", code: str = "", error: str = "") -> HTMLResponse:
    """Google redirects the browser here after the consent screen."""
    if error:
        reason = error.strip()[:80]
        message = (
            "Access was cancelled, so nothing was connected."
            if reason == "access_denied"
            else f"Google returned an error ({reason}). Nothing was connected."
        )
        return _page("Authorization cancelled", message, ok=False, status_code=400)
    try:
        status = get_services().google_auth.complete(state, code)
    except MayaError as exc:
        return _page("Authorization failed", exc.message, ok=False, status_code=400)
    label = "Gmail" if status["service"] == "gmail" else "Google Calendar"
    return _page(
        f"{label} connected",
        "Maya now uses the access you granted. The token stays on this computer.",
        ok=True,
    )


router.add_api_route(
    "/oauth/callback", google_callback, methods=["GET"], response_class=HTMLResponse
)
alias_router.add_api_route(
    ALIAS_CALLBACK_PATH, google_callback, methods=["GET"], response_class=HTMLResponse
)
