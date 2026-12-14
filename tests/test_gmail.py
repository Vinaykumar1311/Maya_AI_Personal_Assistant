"""Gmail tests. Every Google call is a fake; nothing touches the network."""

from __future__ import annotations

import base64
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agents.base import AgentRequest
from app.agents.gmail import (
    READ_ONLY_REFUSAL,
    GmailAgent,
    build_query,
    detect_intent,
    extract_limit,
    format_listing,
)
from app.core.errors import LLMError, MayaError
from app.integrations import gmail_api
from app.integrations.gmail_api import (
    MAX_BODY_CHARS,
    MAX_RESULTS,
    EmailRecord,
    GmailClient,
    html_to_text,
    parse_message,
)
from tests.fakes import FakeEngine


def _encode(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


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


class FakeMessages:
    def __init__(self, messages: dict[str, dict], calls: list, errors: dict | None = None) -> None:
        self.messages = messages
        self.calls = calls
        self.errors = errors or {}

    def list(self, **kwargs):
        self.calls.append(("list", kwargs))
        if "list" in self.errors:
            return FakeRequest(error=self.errors["list"])
        count = int(kwargs.get("maxResults") or 5)
        return FakeRequest({"messages": [{"id": key} for key in list(self.messages)[:count]]})

    def get(self, **kwargs):
        self.calls.append(("get", kwargs))
        if "get" in self.errors:
            return FakeRequest(error=self.errors["get"])
        identifier = kwargs.get("id")
        if identifier not in self.messages:
            return FakeRequest(error=FakeHttpError(404))
        return FakeRequest(self.messages[identifier])


class FakeService:
    def __init__(self, messages: dict[str, dict], errors: dict | None = None) -> None:
        self.calls: list = []
        self._messages = FakeMessages(messages, self.calls, errors)

    def users(self):
        return SimpleNamespace(messages=lambda: self._messages)


def _payload(text: str | None = None, html: str | None = None) -> dict:
    parts = []
    if text is not None:
        parts.append({"mimeType": "text/plain", "body": {"data": _encode(text)}})
    if html is not None:
        parts.append({"mimeType": "text/html", "body": {"data": _encode(html)}})
    return {"mimeType": "multipart/alternative", "headers": [], "parts": parts}


def _message(
    message_id: str = "m1",
    *,
    sender: str = "Asha Rao <asha@example.com>",
    subject: str = "Project update",
    date: str = "Mon, 14 Dec 2026 10:30:00 +0530",
    text: str | None = "The project review is on Friday.",
    html: str | None = None,
    labels: list[str] | None = None,
    snippet: str = "",
) -> dict:
    payload = _payload(text, html)
    payload["headers"] = [
        {"name": "From", "value": sender},
        {"name": "Subject", "value": subject},
        {"name": "Date", "value": date},
    ]
    return {
        "id": message_id,
        "threadId": f"t-{message_id}",
        "snippet": snippet or (text or "")[:120],
        "labelIds": labels or ["INBOX"],
        "payload": payload,
    }


def _client(messages: dict | None = None, errors: dict | None = None) -> tuple[GmailClient, FakeService]:
    service = FakeService(messages if messages is not None else {"m1": _message()}, errors)
    client = GmailClient(service=service)
    return client, service


class _AuthStub:
    def status(self, service: str) -> dict:
        return {"service": service, "configured": True, "connected": True, "reason": "", "scopes": []}


def _agent(engine: FakeEngine | None = None, messages: dict | None = None, errors: dict | None = None):
    client, service = _client(messages, errors)
    return GmailAgent(engine or FakeEngine(text="Fake answer."), client), service


# -- parsing ------------------------------------------------------------
def test_parse_message_reads_sender_subject_date_and_body():
    record = parse_message(_message())
    assert record.id == "m1"
    assert record.sender == "Asha Rao"
    assert record.sender_email == "asha@example.com"
    assert record.subject == "Project update"
    assert record.received_at.startswith("2026-12-14T10:30")
    assert "project review" in record.body.lower()
    assert record.unread is False


def test_plain_text_is_preferred_over_html():
    record = parse_message(
        _message(text="Plain version", html="<p>HTML version</p>", sender="a@b.com", subject="S")
    )
    assert "Plain version" in record.body
    assert "HTML version" not in record.body


def test_html_only_body_is_converted_to_readable_text():
    html = "<p>Hello &amp; welcome</p><script>alert('x')</script><p>See you Friday</p>"
    record = parse_message(_message(text=None, html=html))
    assert "Hello & welcome" in record.body
    assert "See you Friday" in record.body
    assert "<p>" not in record.body
    assert "alert" not in record.body


def test_html_to_text_handles_broken_markup():
    text = html_to_text("<div>Line one<p>Line two<b>bold")
    assert "Line one" in text and "Line two" in text
    assert "<div>" not in text


def test_rfc2047_subject_is_decoded():
    record = parse_message(_message(subject="=?utf-8?q?R=C3=A9union?= demain"))
    assert record.subject == "Réunion demain"


def test_missing_headers_are_safe():
    record = parse_message({"id": "m9", "payload": {"headers": None}})
    assert record.subject == "(no subject)"
    assert record.sender == "(unknown sender)"
    assert record.received_at == ""
    assert record.body == ""


def test_invalid_date_is_ignored():
    record = parse_message(_message(date="not a date"))
    assert record.received_at == ""


def test_long_body_is_truncated():
    record = parse_message(_message(text="x" * (MAX_BODY_CHARS + 500)))
    assert record.body_truncated is True
    assert record.body.endswith("…")
    assert len(record.body) <= MAX_BODY_CHARS + 1


def test_non_object_message_is_rejected():
    with pytest.raises(ValueError):
        parse_message("not a message")  # type: ignore[arg-type]


def test_unread_label_is_reported():
    record = parse_message(_message(labels=["INBOX", "UNREAD"]))
    assert record.unread is True


# -- read-only guarantee ------------------------------------------------
def test_no_write_methods_exist_on_the_client():
    for name in ("send", "reply", "forward", "delete", "trash", "modify", "mark_read", "create_draft"):
        assert not hasattr(GmailClient, name)


def test_client_source_has_no_write_api_calls():
    source = Path(gmail_api.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "messages().send",
        "messages().delete",
        "messages().trash",
        "messages().modify",
        "batchModify",
        "drafts()",
        "insert(",
        "import(",
    ):
        assert forbidden not in source


def test_only_list_and_get_are_called():
    client, service = _client({"m1": _message(), "m2": _message("m2")})
    client.latest(2)
    methods = {name for name, _ in service.calls}
    assert methods == {"list", "get"}


# -- client ------------------------------------------------------------
def test_latest_uses_the_list_and_get_calls():
    client, service = _client({"m1": _message(), "m2": _message("m2")})
    records = client.latest(2)
    assert [record.id for record in records] == ["m1", "m2"]
    list_call = next(call for name, call in service.calls if name == "list")
    assert list_call["userId"] == "me"
    assert list_call["maxResults"] == 2
    assert "q" not in list_call


def test_search_passes_the_query_and_caps_the_limit():
    client, service = _client()
    client.search("from:asha@example.com", 999)
    list_call = next(call for name, call in service.calls if name == "list")
    assert list_call["q"] == "from:asha@example.com"
    assert list_call["maxResults"] == MAX_RESULTS


def test_empty_inbox_returns_an_empty_list():
    client, _ = _client({})
    assert client.latest() == []
    assert client.search("anything") == []


def test_get_returns_one_email():
    client, _ = _client({"m7": _message("m7", subject="Invoice")})
    assert client.get("m7").subject == "Invoice"


@pytest.mark.parametrize("bad_id", ["../../secret", "a b", "", "x" * 200])
def test_invalid_message_id_is_refused(bad_id):
    client, _ = _client()
    with pytest.raises(MayaError):
        client.get(bad_id)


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
def test_api_status_codes_map_to_clear_errors(status, expected):
    client, _ = _client(errors={"list": FakeHttpError(status)})
    with pytest.raises(MayaError) as excinfo:
        client.latest()
    assert expected in excinfo.value.message


def test_network_failure_is_reported():
    client, _ = _client(errors={"list": OSError("network down")})
    with pytest.raises(MayaError) as excinfo:
        client.latest()
    assert "not reachable" in excinfo.value.message


def test_malformed_message_is_skipped_not_fatal():
    client, _ = _client({"m1": _message(), "bad": "not an object"})
    records = client.latest(2)
    assert [record.id for record in records] == ["m1"]


def test_search_without_connection_explains_the_next_step():
    from app.core.config import Settings

    client = GmailClient(Settings(), auth=None)
    ready, reason = client.available()
    assert ready is False
    assert "not configured" in reason


# -- query and intent ---------------------------------------------------
@pytest.mark.parametrize(
    ("message", "query"),
    [
        ("Show emails from Asha", 'from:"Asha"'),
        ("emails from asha@example.com", 'from:"asha@example.com"'),
        ("emails about the launch", '"the launch"'),
        ("mail from last 3 days", "newer_than:3d"),
        ("emails from last 2 weeks", "newer_than:14d"),
        ("what arrived today", "newer_than:1d"),
        ("unread emails", "is:unread"),
        ("show my inbox", ""),
    ],
)
def test_build_query(message, query):
    assert build_query(message) == query


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("Show my latest emails", "latest"),
        ("Find emails from Asha", "search"),
        ("Summarise my unread emails", "summarize"),
        ("What did Asha write about the launch?", "question"),
        ("Do I have unread email?", "question"),
        ("Emails from last 2 days", "search"),
    ],
)
def test_detect_intent(message, intent):
    assert detect_intent(message) == intent


def test_extract_limit():
    assert extract_limit("show my last 3 emails") == 3
    assert extract_limit("show my emails") == 5
    assert extract_limit("show last 999 emails") == MAX_RESULTS


# -- agent --------------------------------------------------------------
def test_agent_lists_latest_email_without_a_model_call():
    engine = FakeEngine(text="should not be used")
    agent, service = _agent(engine, {"m1": _message()})
    result = agent.handle(AgentRequest(message="Show my latest emails"))
    assert "Project update" in result.answer
    assert "Asha Rao" in result.answer
    assert result.metadata["result_count"] == 1
    assert result.metadata["emails"][0]["subject"] == "Project update"
    assert engine.calls == []
    assert {name for name, _ in service.calls} == {"list", "get"}


def test_agent_search_uses_the_query():
    agent, service = _agent(messages={"m1": _message(subject="Launch plan")})
    result = agent.handle(AgentRequest(message="emails about the launch plan"))
    list_call = next(call for name, call in service.calls if name == "list")
    assert list_call["q"] == '"the launch plan"'
    assert "Launch plan" in result.answer


def test_agent_empty_result_is_honest():
    agent, _ = _agent(messages={})
    result = agent.handle(AgentRequest(message="emails from Asha"))
    assert "No email matched" in result.answer
    assert result.metadata["result_count"] == 0


def test_agent_summarises_with_the_model():
    engine = FakeEngine(text="Asha asks for a review on Friday.")
    agent, _ = _agent(engine, {"m1": _message()})
    result = agent.handle(AgentRequest(message="Summarise my emails"))
    assert result.answer == "Asha asks for a review on Friday."
    prompt = engine.calls[0]["prompt"]
    assert "Project update" in prompt
    assert "project review is on Friday" in prompt
    assert "Answer using only these emails" in prompt


def test_agent_answers_a_question_from_email_content():
    engine = FakeEngine(text="The review is on Friday.")
    agent, _ = _agent(engine, {"m1": _message()})
    result = agent.handle(AgentRequest(message="When is the project review?"))
    assert result.answer == "The review is on Friday."
    assert engine.calls[0]["json_mode"] is False


def test_agent_falls_back_to_the_list_when_the_model_fails():
    engine = FakeEngine()
    engine.generate = lambda **kwargs: (_ for _ in ()).throw(LLMError("no model", kind="outage"))
    agent, _ = _agent(engine, {"m1": _message()})
    result = agent.handle(AgentRequest(message="Summarise my emails"))
    assert "Project update" in result.answer
    assert "could not reach the model" in result.answer


def test_agent_refuses_every_write_request():
    for message in (
        "Send an email to Asha",
        "Reply to this email",
        "Forward the message to my manager",
        "Delete this email",
        "Mark my emails as read",
    ):
        agent, service = _agent()
        result = agent.handle(AgentRequest(message=message))
        assert result.answer == READ_ONLY_REFUSAL
        assert result.metadata["read_only"] is True
        assert service.calls == []


def test_agent_lists_when_the_user_says_send_me():
    agent, _ = _agent(messages={"m1": _message()})
    result = agent.handle(AgentRequest(message="Send me my latest emails"))
    assert "Project update" in result.answer


def test_agent_without_a_connection_asks_to_connect():
    from app.core.config import Settings

    agent = GmailAgent(FakeEngine(), GmailClient(Settings(), auth=None))
    result = agent.handle(AgentRequest(message="Show my emails"))
    assert "not configured" in result.answer
    assert result.metadata["connected"] is False


def test_format_listing_marks_unread_email():
    record = EmailRecord(id="m1", sender="Asha", subject="Hello", unread=True, body="Hi")
    text = format_listing([record], heading="1 email")
    assert "unread" in text
    assert "Hello" in text


# -- routes -------------------------------------------------------------
def _use_fake_gmail(services, messages: dict | None = None, errors: dict | None = None):
    client, service = _client(messages, errors)
    services.google_auth = _AuthStub()
    services.gmail = client
    return service


def test_gmail_route_lists_email(client, services):
    _use_fake_gmail(services, {"m1": _message()})
    body = client.get("/api/gmail/messages?limit=5").json()
    assert body["count"] == 1
    assert body["emails"][0]["subject"] == "Project update"
    assert body["query"] == ""


def test_gmail_route_searches(client, services):
    service = _use_fake_gmail(services, {"m1": _message()})
    body = client.get("/api/gmail/messages?query=from:asha&limit=3").json()
    assert body["query"] == "from:asha"
    list_call = next(call for name, call in service.calls if name == "list")
    assert list_call["q"] == "from:asha"
    assert list_call["maxResults"] == 3


def test_gmail_route_returns_one_email(client, services):
    _use_fake_gmail(services, {"m1": _message()})
    body = client.get("/api/gmail/messages/m1").json()
    assert body["email"]["id"] == "m1"
    assert "project review" in body["email"]["body"].lower()


def test_gmail_route_rejects_an_invalid_limit(client, services):
    _use_fake_gmail(services)
    assert client.get("/api/gmail/messages?limit=100").status_code == 422
    assert client.get("/api/gmail/messages?limit=0").status_code == 422


def test_gmail_route_reports_not_connected(client):
    response = client.get("/api/gmail/messages")
    assert response.status_code == 503
    assert "GOOGLE_CREDENTIALS_FILE" in response.json()["error"]


def test_gmail_route_reports_api_failure(client, services):
    _use_fake_gmail(services, errors={"list": FakeHttpError(403)})
    response = client.get("/api/gmail/messages")
    assert response.status_code == 403
    assert "refused" in response.json()["error"]


def test_gmail_route_reports_a_missing_email(client, services):
    _use_fake_gmail(services, {"m1": _message()})
    response = client.get("/api/gmail/messages/missing")
    assert response.status_code == 404
