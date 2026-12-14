"""Google OAuth 2.0 for Gmail and Calendar.

Rules this module enforces:

- the scopes are fixed here, so no setting can widen them;
- Gmail gets ``gmail.readonly`` only; Calendar gets ``calendar.events`` only;
- each service keeps its own token file, so one consent never covers the other;
- tokens are written to the local data directory and never returned by the API;
- token values, client secrets and refresh tokens never reach a log line.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.core.config import Settings
from app.core.errors import MayaError

logger = logging.getLogger(__name__)

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"

# The only scopes Maya can ask for. Read-only mail, and calendar events only.
SCOPES: dict[str, tuple[str, ...]] = {
    "gmail": (GMAIL_SCOPE,),
    "calendar": (CALENDAR_SCOPE,),
}
SERVICES: tuple[str, ...] = ("gmail", "calendar")

STATE_TTL_SECONDS = 600
TOKEN_FILE_NAME = "token.json"
_CLIENT_SECTIONS = ("installed", "web")


class GoogleAuthError(MayaError):
    """A Google authorization or token problem the user can act on."""

    kind = "google_auth"
    status_code = 503


def check_service(service: str) -> str:
    value = (service or "").strip().lower()
    if value not in SCOPES:
        raise MayaError(
            "Unknown Google service. Use 'gmail' or 'calendar'.",
            kind="validation",
            status_code=400,
        )
    return value


class GoogleAuth:
    """Authorization URLs, code exchange, token storage and token refresh."""

    def __init__(
        self,
        settings: Settings,
        *,
        flow_factory: Callable[[str, Path, list[str], str], Any] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self._flow_factory = flow_factory
        self._clock = clock
        self._states: dict[str, tuple[str, float, str | None]] = {}

    # -- configuration ---------------------------------------------------
    @property
    def credentials_file(self) -> Path:
        return self.settings.resolved_google_credentials_file

    def client_error(self) -> str:
        """Return why the OAuth client file cannot be used, or ''."""
        path = self.credentials_file
        if not path.is_file():
            return (
                "The Google OAuth client file is missing. Set GOOGLE_CREDENTIALS_FILE "
                "to the desktop client JSON from Google Cloud."
            )
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "The Google OAuth client file is not readable JSON."
        if not isinstance(data, dict) or not any(key in data for key in _CLIENT_SECTIONS):
            return "The Google OAuth client file has no 'installed' or 'web' section."
        return ""

    def token_path(self, service: str) -> Path:
        return self.settings.google_tokens_dir / check_service(service) / TOKEN_FILE_NAME

    # -- status ----------------------------------------------------------
    def status(self, service: str) -> dict[str, Any]:
        service = check_service(service)
        reason = self.client_error()
        return {
            "service": service,
            "configured": not reason,
            "connected": self.token_path(service).is_file(),
            "reason": reason,
            "scopes": list(SCOPES[service]),
        }

    def status_all(self) -> dict[str, Any]:
        services = {name: self.status(name) for name in SERVICES}
        reason = self.client_error()
        return {
            "services": services,
            "credentials_configured": not reason,
            "reason": reason,
            "redirect_uri": self.settings.google_redirect_uri,
        }

    # -- authorization ---------------------------------------------------
    def start(self, service: str) -> dict[str, Any]:
        """Build the Google consent URL and remember its one-time state."""
        service = check_service(service)
        reason = self.client_error()
        if reason:
            raise GoogleAuthError(reason)

        self._purge_states()
        state = secrets.token_urlsafe(24)

        flow = self._build_flow(service)
        url, returned_state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="false",
            prompt="consent",
            state=state,
        )
        self._states[state] = (
            service,
            self._clock() + STATE_TTL_SECONDS,
            getattr(flow, "code_verifier", None),
        )
        return {
            "service": service,
            "auth_url": url,
            "state": returned_state,
            "redirect_uri": self.settings.google_redirect_uri,
            "scopes": list(SCOPES[service]),
        }

    def complete(self, state: str, code: str) -> dict[str, Any]:
        """Exchange an authorization code for a token. State is single use."""
        record = self._states.pop((state or "").strip(), None)
        if record is None:
            raise GoogleAuthError(
                "The Google authorization link is not valid or was already used. Start again.",
                status_code=400,
            )
        # Backwards-compatible unpacking for any two-tuple state records.
        if len(record) == 2:
            service, expires_at = record
            code_verifier = None
        else:
            service, expires_at, code_verifier = record
        if self._clock() > expires_at:
            raise GoogleAuthError(
                "The Google authorization link expired. Start again.", status_code=400
            )
        if not (code or "").strip():
            raise GoogleAuthError(
                "Google did not return an authorization code. Start again.", status_code=400
            )
        if not code_verifier:
            raise GoogleAuthError(
                "Google authorization is missing a PKCE code verifier. Start again.",
                status_code=400,
            )

        flow = self._build_flow(service)
        flow.code_verifier = code_verifier
        try:
            flow.fetch_token(code=code.strip())
        except Exception as exc:  # provider text may echo request details
            logger.warning("Google code exchange failed (%s)", type(exc).__name__)
            raise GoogleAuthError(
                "Google did not accept the authorization. Start again.", status_code=400
            ) from exc

        credentials = flow.credentials
        self._verify_scopes(service, list(getattr(credentials, "scopes", None) or []))
        self._save(service, credentials)
        if not getattr(credentials, "refresh_token", None):
            logger.warning("Google %s connected without a refresh token", service)
        logger.info("Google %s connected", service)
        return self.status(service)

    def disconnect(self, service: str) -> dict[str, Any]:
        service = check_service(service)
        self._remove_token(service)
        return self.status(service)

    # -- credentials -----------------------------------------------------
    def credentials(self, service: str) -> Any:
        """A usable credential object, refreshed when needed."""
        service = check_service(service)
        path = self.token_path(service)
        if not path.is_file():
            raise GoogleAuthError(
                f"{service.title()} is not connected. Use the Connect Google account button.",
                status_code=401,
            )
        credentials = self._load(path)
        self._verify_scopes(service, list(getattr(credentials, "scopes", None) or []))
        if getattr(credentials, "expired", False):
            self._refresh(service, credentials)
        return credentials

    def _client_credentials(self) -> tuple[str | None, str | None]:
        """Read client_id/client_secret from the configured OAuth client file."""
        try:
            data = json.loads(self.credentials_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, None
        if not isinstance(data, dict):
            return None, None
        for section in _CLIENT_SECTIONS:
            block = data.get(section)
            if isinstance(block, dict):
                return block.get("client_id"), block.get("client_secret")
        return None, None

    def _quarantine(self, path: Path) -> None:
        """Move an unreadable token aside for diagnosis instead of deleting it."""
        if not path.is_file():
            return
        target = path.with_name(path.name + ".corrupt")
        counter = 1
        while target.exists():
            target = path.with_name(f"{path.name}.corrupt.{counter}")
            counter += 1
        try:
            path.replace(target)
        except OSError:
            path.unlink(missing_ok=True)

    def _load(self, path: Path) -> Any:
        try:
            raw = path.read_text(encoding="utf-8")
            info = json.loads(raw)
        except (OSError, ValueError) as exc:
            logger.warning("Saved Google token could not be read (%s)", type(exc).__name__)
            self._quarantine(path)
            raise GoogleAuthError(
                "The saved Google token cannot be used. Connect the account again.",
                status_code=401,
            ) from exc
        if not isinstance(info, dict):
            logger.warning("Saved Google token could not be read (ValueError)")
            self._quarantine(path)
            raise GoogleAuthError(
                "The saved Google token cannot be used. Connect the account again.",
                status_code=401,
            )

        client_id = info.get("client_id")
        client_secret = info.get("client_secret")
        if not client_id or not client_secret:
            recovered_id, recovered_secret = self._client_credentials()
            client_id = client_id or recovered_id
            client_secret = client_secret or recovered_secret

        refresh_token = info.get("refresh_token")
        if refresh_token is None:
            refresh_token = info.get("refresh_token")  # keep None if absent

        scopes = info.get("scopes")
        if scopes is None and isinstance(info.get("scope"), str):
            scopes = info["scope"].split()

        expiry_raw = info.get("expiry")
        expiry = None
        if isinstance(expiry_raw, str) and expiry_raw:
            try:
                expiry = datetime.strptime(
                    expiry_raw.rstrip("Z").split(".")[0], "%Y-%m-%dT%H:%M:%S"
                )
            except ValueError:
                expiry = None
        if expiry is None:
            expiry = datetime.utcnow()

        try:
            from google.oauth2.credentials import Credentials

            return Credentials(
                token=info.get("token"),
                refresh_token=refresh_token,
                token_uri=info.get("token_uri")
                or "https://oauth2.googleapis.com/token",
                client_id=client_id,
                client_secret=client_secret,
                scopes=scopes,
                expiry=expiry,
                quota_project_id=info.get("quota_project_id"),
                rapt_token=info.get("rapt_token"),
                trust_boundary=info.get("trust_boundary"),
                universe_domain=info.get("universe_domain"),
                account=info.get("account", ""),
            )
        except Exception as exc:
            logger.warning("Saved Google token could not be read (%s)", type(exc).__name__)
            self._quarantine(path)
            raise GoogleAuthError(
                "The saved Google token cannot be used. Connect the account again.",
                status_code=401,
            ) from exc

    def _refresh(self, service: str, credentials: Any) -> None:
        if not getattr(credentials, "refresh_token", None):
            self._remove_token(service)
            raise GoogleAuthError(
                "The Google session ended and cannot be renewed. Connect the account again.",
                status_code=401,
            )
        try:
            from google.auth.transport.requests import Request

            credentials.refresh(Request())
        except Exception as exc:
            text = str(exc).lower()
            if "invalid_grant" in text:
                self._remove_token(service)
                logger.info("Google %s token was revoked; token file removed", service)
                raise GoogleAuthError(
                    "Google access was revoked or expired. Connect the account again.",
                    status_code=401,
                ) from exc
            logger.warning("Google token refresh failed (%s)", type(exc).__name__)
            raise GoogleAuthError(
                "Maya could not renew the Google session. Check the network and try again.",
                status_code=502,
            ) from exc
        self._save(service, credentials)

    def _save(self, service: str, credentials: Any) -> None:
        client_id, client_secret = self._client_credentials()
        if not getattr(credentials, "client_id", None) and client_id:
            credentials.client_id = client_id
        if not getattr(credentials, "client_secret", None) and client_secret:
            credentials.client_secret = client_secret
        path = self.token_path(service)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(credentials.to_json(), encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:  # Windows honours this only partly; the folder is local
            pass

    def _remove_token(self, service: str) -> None:
        self.token_path(service).unlink(missing_ok=True)

    # -- helpers ---------------------------------------------------------
    def _build_flow(self, service: str) -> Any:
        scopes = list(SCOPES[service])
        redirect_uri = self.settings.google_redirect_uri
        if self._flow_factory is not None:
            return self._flow_factory(service, self.credentials_file, scopes, redirect_uri)
        try:
            from google_auth_oauthlib.flow import Flow
        except ImportError as exc:  # pragma: no cover - dependency error
            raise GoogleAuthError(
                "google-auth-oauthlib is not installed. Run: pip install -r requirements.txt"
            ) from exc
        try:
            return Flow.from_client_secrets_file(
                str(self.credentials_file), scopes=scopes, redirect_uri=redirect_uri
            )
        except (OSError, ValueError) as exc:
            logger.warning("Google client file could not be loaded (%s)", type(exc).__name__)
            raise GoogleAuthError(
                "The Google OAuth client file is not valid. Check GOOGLE_CREDENTIALS_FILE."
            ) from exc

    def _verify_scopes(self, service: str, granted: list[str]) -> None:
        allowed = set(SCOPES[service])
        granted_set = {scope for scope in granted if scope}
        extra = granted_set - allowed
        if extra:
            raise GoogleAuthError(
                "Google returned access Maya did not ask for. Connect again and grant "
                "only the access that Maya requests.",
                status_code=400,
            )
        missing = allowed - granted_set
        if missing:
            raise GoogleAuthError(
                "Google did not grant the access Maya needs. Connect again and accept "
                "the requested access.",
                status_code=400,
            )

    def _purge_states(self) -> None:
        now = self._clock()
        for state, (_, expires_at, _) in list(self._states.items()):
            if expires_at < now:
                self._states.pop(state, None)
