"""Google OAuth tests. No network call and no real Google account is used."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from google.auth.exceptions import RefreshError, TransportError
from google.oauth2.credentials import Credentials

from app.core.config import Settings
from app.core.errors import MayaError
from app.integrations.google_auth import (
    CALENDAR_SCOPE,
    GMAIL_SCOPE,
    SCOPES,
    GoogleAuth,
)

CLIENT_ID = "test-client.apps.googleusercontent.com"
CLIENT_SECRET = "test-client-secret-value"
REDIRECT_URI = "http://127.0.0.1:8000/api/google/oauth/callback"

CLIENT_CONFIG = {
    "installed": {
        "client_id": CLIENT_ID,
        "project_id": "maya-test",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_secret": CLIENT_SECRET,
        "redirect_uris": ["http://127.0.0.1"],
    }
}


def _settings(tmp_path: Path, *, client_file: Path | None = None) -> Settings:
    file_path = client_file or (tmp_path / "credentials.json")
    if client_file is None:
        file_path.write_text(json.dumps(CLIENT_CONFIG), encoding="utf-8")
    return Settings(
        google_credentials_file=file_path,
        google_token_dir=tmp_path / "data" / "google",
        google_redirect_uri=REDIRECT_URI,
    )


def _credentials(scopes, *, expired: bool = False, refresh_token: str | None = "refresh-token-value") -> Credentials:
    minutes = -5 if expired else 60
    return Credentials(
        token="access-token-value",
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        scopes=list(scopes),
        expiry=datetime.now(timezone.utc) + timedelta(minutes=minutes),
    )


def _write_token(auth: GoogleAuth, service: str, credentials: Credentials) -> Path:
    path = auth.token_path(service)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(credentials.to_json(), encoding="utf-8")
    return path


class FakeFlow:
    def __init__(self, credentials: Credentials, *, code_verifier: str | None = "test-code-verifier") -> None:
        self.credentials = credentials
        self.url_kwargs: dict = {}
        self.code = ""
        self.code_verifier = code_verifier
        self.code_verifier_used: str | None = None

    def authorization_url(self, **kwargs):
        self.url_kwargs = kwargs
        if self.code_verifier is None and kwargs.get("autogenerate_code_verifier", True):
            self.code_verifier = "generated-code-verifier"
        return "https://accounts.google.com/o/oauth2/auth?fake=1", kwargs["state"]

    def fetch_token(self, **kwargs) -> None:
        kwargs.setdefault("code_verifier", self.code_verifier)
        self.code = kwargs.get("code", "")
        self.code_verifier_used = kwargs.get("code_verifier")


def _auth_with_flow(tmp_path: Path, credentials: Credentials) -> tuple[GoogleAuth, FakeFlow]:
    flow = FakeFlow(credentials)
    auth = GoogleAuth(
        _settings(tmp_path),
        flow_factory=lambda service, path, scopes, redirect: flow,
    )
    return auth, flow


# -- scopes and configuration -------------------------------------------
def test_scopes_are_fixed_and_least_privilege():
    assert SCOPES["gmail"] == (GMAIL_SCOPE,)
    assert SCOPES["calendar"] == (CALENDAR_SCOPE,)
    assert GMAIL_SCOPE == "https://www.googleapis.com/auth/gmail.readonly"
    assert CALENDAR_SCOPE == "https://www.googleapis.com/auth/calendar.events"
    joined = " ".join(GMAIL_SCOPE.split() + CALENDAR_SCOPE.split())
    for forbidden in ("gmail.modify", "gmail.send", "gmail.compose", "mail.google.com", "calendar"):
        assert forbidden not in joined or forbidden == "calendar"


def test_status_reports_a_missing_client_file(tmp_path):
    auth = GoogleAuth(_settings(tmp_path, client_file=tmp_path / "absent.json"))
    status = auth.status_all()
    gmail = status["services"]["gmail"]
    assert gmail["configured"] is False
    assert gmail["connected"] is False
    assert "GOOGLE_CREDENTIALS_FILE" in gmail["reason"]
    assert status["credentials_configured"] is False


def test_client_file_without_a_client_section_is_reported(tmp_path):
    path = tmp_path / "credentials.json"
    path.write_text(json.dumps({"something": "else"}), encoding="utf-8")
    auth = GoogleAuth(_settings(tmp_path, client_file=path))
    assert auth.status("gmail")["configured"] is False
    assert "installed" in auth.status("gmail")["reason"]


def test_start_without_a_client_file_raises_a_clear_error(tmp_path):
    auth = GoogleAuth(_settings(tmp_path, client_file=tmp_path / "absent.json"))
    with pytest.raises(MayaError) as excinfo:
        auth.start("gmail")
    assert excinfo.value.kind == "google_auth"
    assert "GOOGLE_CREDENTIALS_FILE" in excinfo.value.message


def test_start_uses_the_real_flow_with_fixed_scope_and_redirect(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    result = auth.start("gmail")
    url = result["auth_url"]
    assert url.startswith("https://accounts.google.com/o/oauth2/auth")
    assert "gmail.readonly" in url
    assert "calendar.events" not in url
    assert "redirect_uri" in url
    assert "127.0.0.1" in url
    assert "access_type=offline" in url
    assert result["state"] in url


def test_unknown_service_is_rejected(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    with pytest.raises(MayaError) as excinfo:
        auth.start("drive")
    assert excinfo.value.status_code == 400


# -- authorization state ------------------------------------------------
def test_state_is_single_use(tmp_path):
    auth, _ = _auth_with_flow(tmp_path, _credentials([GMAIL_SCOPE]))
    state = auth.start("gmail")["state"]
    auth.complete(state, "code-1")
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "code-1")
    assert "already used" in excinfo.value.message


def test_unknown_state_is_rejected(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    with pytest.raises(MayaError) as excinfo:
        auth.complete("not-a-state", "code")
    assert excinfo.value.status_code == 400


def test_expired_state_is_rejected(tmp_path):
    now = [1000.0]
    auth = GoogleAuth(_settings(tmp_path), clock=lambda: now[0])
    state = auth.start("gmail")["state"]
    now[0] += 601
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "code")
    assert "expired" in excinfo.value.message


def test_missing_code_is_rejected(tmp_path):
    auth, _ = _auth_with_flow(tmp_path, _credentials([GMAIL_SCOPE]))
    state = auth.start("gmail")["state"]
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "  ")
    assert "authorization code" in excinfo.value.message


# -- code exchange and token storage ------------------------------------
def test_complete_saves_a_separate_token_file_per_service(tmp_path):
    auth, flow = _auth_with_flow(tmp_path, _credentials([GMAIL_SCOPE]))
    state = auth.start("gmail")["state"]
    status = auth.complete(state, "code-abc")

    assert flow.code == "code-abc"
    assert status["connected"] is True
    gmail_token = auth.token_path("gmail")
    assert gmail_token.is_file()
    assert gmail_token.parent.name == "gmail"
    assert "refresh-token-value" in gmail_token.read_text(encoding="utf-8")
    assert auth.token_path("calendar").exists() is False
    assert auth.status("calendar")["connected"] is False


def test_complete_refuses_extra_scope_and_saves_nothing(tmp_path):
    broad = _credentials([GMAIL_SCOPE, "https://www.googleapis.com/auth/gmail.modify"])
    auth, _ = _auth_with_flow(tmp_path, broad)
    state = auth.start("gmail")["state"]
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "code")
    assert "did not ask for" in excinfo.value.message
    assert auth.token_path("gmail").exists() is False


def test_complete_refuses_a_missing_scope(tmp_path):
    auth, _ = _auth_with_flow(tmp_path, _credentials([]))
    state = auth.start("calendar")["state"]
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "code")
    assert "did not grant" in excinfo.value.message
    assert auth.token_path("calendar").exists() is False


def test_failed_code_exchange_does_not_log_or_store_the_code(tmp_path, caplog):
    class FailingFlow(FakeFlow):
        def fetch_token(self, **kwargs) -> None:
            raise ValueError(f"bad code {kwargs.get('code')}")

    flow = FailingFlow(_credentials([GMAIL_SCOPE]))
    auth = GoogleAuth(_settings(tmp_path), flow_factory=lambda *args: flow)
    state = auth.start("gmail")["state"]
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "secret-code-value")
    assert "secret-code-value" not in excinfo.value.message
    assert "secret-code-value" not in caplog.text


# -- token loading, refresh and revocation ------------------------------
def test_valid_token_is_returned_without_refresh(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    _write_token(auth, "gmail", _credentials([GMAIL_SCOPE]))
    credentials = auth.credentials("gmail")
    assert credentials.token == "access-token-value"


def test_expired_token_is_refreshed_and_saved(tmp_path, monkeypatch):
    auth = GoogleAuth(_settings(tmp_path))
    path = _write_token(auth, "gmail", _credentials([GMAIL_SCOPE], expired=True))
    calls: list[str] = []

    def fake_refresh(self, request):
        calls.append(self.refresh_token or "")
        self.token = "refreshed-access-token"
        self.expiry = datetime.now(timezone.utc) + timedelta(hours=1)

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)
    credentials = auth.credentials("gmail")

    assert credentials.token == "refreshed-access-token"
    assert calls == ["refresh-token-value"]
    assert "refreshed-access-token" in path.read_text(encoding="utf-8")


def test_revoked_token_is_removed_and_reported(tmp_path, monkeypatch):
    auth = GoogleAuth(_settings(tmp_path))
    path = _write_token(auth, "gmail", _credentials([GMAIL_SCOPE], expired=True))

    def fake_refresh(self, request):
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    assert "revoked" in excinfo.value.message
    assert path.exists() is False


def test_network_failure_on_refresh_keeps_the_token(tmp_path, monkeypatch):
    auth = GoogleAuth(_settings(tmp_path))
    path = _write_token(auth, "gmail", _credentials([GMAIL_SCOPE], expired=True))

    def fake_refresh(self, request):
        raise TransportError("connection refused")

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    assert "network" in excinfo.value.message
    assert path.is_file()


def test_expired_token_without_refresh_token_requires_reconnect(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    path = _write_token(
        auth, "gmail", _credentials([GMAIL_SCOPE], expired=True, refresh_token=None)
    )
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    assert "Connect the account again" in excinfo.value.message
    assert path.exists() is False


def test_token_with_the_wrong_service_scope_is_refused(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    _write_token(auth, "gmail", _credentials([CALENDAR_SCOPE]))
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    assert "did not ask for" in excinfo.value.message


def test_corrupt_token_file_gives_a_safe_error(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    path = auth.token_path("gmail")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    assert "Connect the account again" in excinfo.value.message
    assert "{not json" not in excinfo.value.message
    assert path.exists() is False


def test_not_connected_credentials_explain_the_next_step(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("calendar")
    assert excinfo.value.status_code == 401
    assert "not connected" in excinfo.value.message


def test_disconnect_removes_only_that_token(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    _write_token(auth, "gmail", _credentials([GMAIL_SCOPE]))
    _write_token(auth, "calendar", _credentials([CALENDAR_SCOPE]))
    status = auth.disconnect("gmail")
    assert status["connected"] is False
    assert auth.token_path("gmail").exists() is False
    assert auth.token_path("calendar").is_file()


# -- secrets never leave the module -------------------------------------
def test_status_contains_no_token_or_client_secret(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    _write_token(auth, "gmail", _credentials([GMAIL_SCOPE]))
    payload = json.dumps(auth.status_all())
    for secret in ("access-token-value", "refresh-token-value", CLIENT_SECRET, CLIENT_ID):
        assert secret not in payload


def test_error_messages_contain_no_token_values(tmp_path, monkeypatch):
    auth = GoogleAuth(_settings(tmp_path))
    _write_token(auth, "gmail", _credentials([GMAIL_SCOPE], expired=True))

    def fake_refresh(self, request):
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    for secret in ("access-token-value", "refresh-token-value", CLIENT_SECRET):
        assert secret not in excinfo.value.message


# -- API routes ---------------------------------------------------------
def test_google_status_route_lists_both_services(client):
    body = client.get("/api/google/status").json()
    assert set(body["services"]) == {"gmail", "calendar"}
    assert body["services"]["gmail"]["configured"] is False
    assert "scopes" in body["services"]["gmail"]


def test_google_connect_without_a_client_file_returns_503(client):
    response = client.post("/api/google/connect", json={"service": "gmail"})
    assert response.status_code == 503
    assert response.json()["kind"] == "google_auth"


def test_google_connect_rejects_an_unknown_service(client):
    response = client.post("/api/google/connect", json={"service": "drive"})
    assert response.status_code == 400


def test_google_connect_returns_an_auth_url(client, services, tmp_path):
    flow = FakeFlow(_credentials([GMAIL_SCOPE]))
    services.google_auth = GoogleAuth(
        _settings(tmp_path), flow_factory=lambda *args: flow
    )
    response = client.post("/api/google/connect", json={"service": "gmail"})
    assert response.status_code == 200
    body = response.json()
    assert body["auth_url"].startswith("https://accounts.google.com")
    assert body["scopes"] == [GMAIL_SCOPE]
    assert flow.url_kwargs["access_type"] == "offline"
    assert "token" not in json.dumps(body).lower().replace("token_type", "")


def test_google_callback_with_a_bad_state_returns_an_html_page(client):
    response = client.get("/api/google/oauth/callback?state=bad&code=x")
    assert response.status_code == 400
    assert "text/html" in response.headers["content-type"]
    assert "not valid" in response.text


def test_google_callback_reports_a_cancelled_consent(client):
    response = client.get("/api/google/oauth/callback?error=access_denied")
    assert response.status_code == 400
    assert "cancelled" in response.text


def test_google_callback_alias_path_answers(client):
    response = client.get("/api/integrations/auth/callback?state=bad&code=x")
    assert response.status_code == 400
    assert "not valid" in response.text


def test_google_callback_connects_and_returns_a_page(client, services, tmp_path):
    flow = FakeFlow(_credentials([CALENDAR_SCOPE]))
    services.google_auth = GoogleAuth(
        _settings(tmp_path), flow_factory=lambda *args: flow
    )
    state = client.post("/api/google/connect", json={"service": "calendar"}).json()["state"]
    response = client.get(f"/api/google/oauth/callback?state={state}&code=code-1")
    assert response.status_code == 200
    assert "Google Calendar connected" in response.text
    status = client.get("/api/google/status").json()["services"]["calendar"]
    assert status["connected"] is True


def test_google_disconnect_route_forgets_the_token(client, services, tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    _write_token(auth, "gmail", _credentials([GMAIL_SCOPE]))
    services.google_auth = auth
    body = client.post("/api/google/disconnect", json={"service": "gmail"}).json()
    assert body["connected"] is False


# -- PKCE and least-privilege regression --------------------------------
def test_start_sets_include_granted_scopes_false(tmp_path):
    auth, flow = _auth_with_flow(tmp_path, _credentials([GMAIL_SCOPE]))
    auth.start("gmail")
    assert flow.url_kwargs["include_granted_scopes"] == "false"
    assert flow.url_kwargs["access_type"] == "offline"
    assert flow.url_kwargs["prompt"] == "consent"


def test_pkce_verifier_is_persisted_and_restored(tmp_path):
    creds = _credentials([GMAIL_SCOPE])
    first_flow = FakeFlow(creds, code_verifier="verifier-abc")
    second_flow = FakeFlow(creds, code_verifier=None)
    auth = GoogleAuth(_settings(tmp_path), flow_factory=lambda *args: first_flow)
    state = auth.start("gmail")["state"]
    assert first_flow.code_verifier == "verifier-abc"

    auth._flow_factory = lambda *args: second_flow
    status = auth.complete(state, "code-xyz")
    assert status["connected"] is True
    assert second_flow.code_verifier == "verifier-abc"
    assert second_flow.code_verifier_used == "verifier-abc"


def test_missing_pkce_verifier_is_rejected(tmp_path):
    creds = _credentials([GMAIL_SCOPE])

    class NoVerifierFlow(FakeFlow):
        def authorization_url(self, **kwargs):
            self.url_kwargs = kwargs
            self.code_verifier = None
            return "https://accounts.google.com/o/oauth2/auth?fake=1", kwargs["state"]

    flow = NoVerifierFlow(creds, code_verifier=None)
    auth = GoogleAuth(_settings(tmp_path), flow_factory=lambda *args: flow)
    state = auth.start("gmail")["state"]
    assert flow.code_verifier is None
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "code")
    assert "code verifier" in excinfo.value.message.lower()
    assert auth.token_path("gmail").exists() is False


def test_separate_services_do_not_share_oauth_state(tmp_path):
    creds_g = _credentials([GMAIL_SCOPE])
    creds_c = _credentials([CALENDAR_SCOPE])
    flows = {
        "gmail": FakeFlow(creds_g, code_verifier="gmail-verifier"),
        "calendar": FakeFlow(creds_c, code_verifier="calendar-verifier"),
    }
    auth = GoogleAuth(
        _settings(tmp_path), flow_factory=lambda service, path, scopes, redirect: flows[service]
    )
    gmail_state = auth.start("gmail")["state"]
    calendar_state = auth.start("calendar")["state"]
    assert gmail_state != calendar_state

    auth.complete(gmail_state, "code-gmail")
    with pytest.raises(MayaError):
        auth.complete(gmail_state, "code-gmail")
    calendar_status = auth.complete(calendar_state, "code-calendar")
    assert calendar_status["connected"] is True


def test_strict_scope_validation_rejects_extra_and_missing(tmp_path):
    broad = _credentials([GMAIL_SCOPE, "https://www.googleapis.com/auth/gmail.modify"])
    auth, _ = _auth_with_flow(tmp_path, broad)
    state = auth.start("gmail")["state"]
    with pytest.raises(MayaError) as excinfo:
        auth.complete(state, "code")
    assert "did not ask for" in excinfo.value.message

    auth2, _ = _auth_with_flow(tmp_path, _credentials([]))
    state2 = auth2.start("calendar")["state"]
    with pytest.raises(MayaError) as excinfo2:
        auth2.complete(state2, "code")
    assert "did not grant" in excinfo2.value.message


# -- token loading robustness -------------------------------------------
def test_token_without_refresh_token_loads_until_expiry(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    creds = _credentials([GMAIL_SCOPE], refresh_token=None)
    _write_token(auth, "gmail", creds)
    loaded = auth.credentials("gmail")
    assert loaded.token == "access-token-value"
    assert loaded.refresh_token is None


def test_expired_token_without_refresh_token_is_removed(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    path = _write_token(auth, "gmail", _credentials([GMAIL_SCOPE], expired=True, refresh_token=None))
    with pytest.raises(MayaError) as excinfo:
        auth.credentials("gmail")
    assert "Connect the account again" in excinfo.value.message
    assert path.exists() is False


def test_corrupt_token_is_quarantined_not_silently_deleted(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    path = auth.token_path("gmail")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(MayaError):
        auth.credentials("gmail")
    assert path.exists() is False
    quarantined = list(path.parent.glob("token.json.corrupt*"))
    assert quarantined, "corrupt token should be quarantined for diagnosis"


def test_missing_client_credentials_are_recovered_from_client_file(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    path = auth.token_path("gmail")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write a token missing client_id/client_secret but with a refresh_token.
    import json as _json

    path.write_text(
        _json.dumps(
            {
                "token": "access-token-value",
                "refresh_token": "refresh-token-value",
                "scopes": [GMAIL_SCOPE],
                "expiry": "2099-01-01T00:00:00",
            }
        ),
        encoding="utf-8",
    )
    loaded = auth.credentials("gmail")
    assert loaded.client_id == CLIENT_ID
    assert loaded.client_secret == CLIENT_SECRET


def test_load_handles_space_separated_scope_string(tmp_path):
    auth = GoogleAuth(_settings(tmp_path))
    path = auth.token_path("gmail")
    path.parent.mkdir(parents=True, exist_ok=True)
    import json as _json

    path.write_text(
        _json.dumps(
            {
                "token": "access-token-value",
                "refresh_token": "refresh-token-value",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "scope": GMAIL_SCOPE,
                "expiry": "2099-01-01T00:00:00",
            }
        ),
        encoding="utf-8",
    )
    loaded = auth.credentials("gmail")
    assert loaded.scopes == [GMAIL_SCOPE]


def test_complete_saves_token_even_without_refresh_token(tmp_path):
    class NoRefreshFlow(FakeFlow):
        def __init__(self, credentials):
            super().__init__(credentials, code_verifier="v")
            self.credentials = _credentials([GMAIL_SCOPE], refresh_token=None)

    flow = NoRefreshFlow(_credentials([GMAIL_SCOPE], refresh_token=None))
    auth = GoogleAuth(_settings(tmp_path), flow_factory=lambda *args: flow)
    state = auth.start("gmail")["state"]
    status = auth.complete(state, "code-abc")
    assert status["connected"] is True
    assert auth.token_path("gmail").is_file()
    loaded = auth.credentials("gmail")
    assert loaded.refresh_token is None
