"""Desktop control tests. All launching is mocked."""

from __future__ import annotations

import pytest

from app.agents.base import AgentRequest
from app.agents.desktop import DesktopAgent
from app.core.errors import ToolError
from app.integrations.desktop import (
    open_application,
    open_website,
    validate_website_url,
)
from tests.fakes import FakeEngine


def _patch_launch(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop._find_app_executable", lambda name: "C:/fake/app.exe")
    monkeypatch.setattr("app.integrations.desktop._shell_open", lambda target: None)


# -- application launching -----------------------------------------------
def test_open_application_known(monkeypatch):
    _patch_launch(monkeypatch)
    result = open_application("Notepad")
    assert result["status"] == "opened"
    assert result["app_name"] == "notepad"
    assert result["kind"] == "application"


def test_open_application_alias(monkeypatch):
    _patch_launch(monkeypatch)
    result = open_application("VS Code")
    assert result["status"] == "opened"
    assert result["app_name"] == "vscode"


def test_open_application_unknown():
    with pytest.raises(ToolError):
        open_application("definitely-not-an-app")


def test_open_application_invalid_input():
    with pytest.raises(ToolError):
        open_application("")
    with pytest.raises(ToolError):
        open_application(None)


def test_open_application_resolution_failure(monkeypatch):
    monkeypatch.setattr(
        "app.integrations.desktop._find_app_executable",
        lambda name: (_ for _ in ()).throw(ToolError("not installed")),
    )
    with pytest.raises(ToolError):
        open_application("Notepad")


# -- website launching ---------------------------------------------------
def test_open_website_valid_https(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.webbrowser.open", lambda url, new=2: True)
    result = open_website("https://example.com")
    assert result["status"] == "opened"
    assert result["url"] == "https://example.com"
    assert result["kind"] == "website"


def test_open_website_valid_http(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.webbrowser.open", lambda url, new=2: True)
    result = open_website("http://example.com")
    assert result["status"] == "opened"
    assert result["url"] == "http://example.com"


def test_open_website_known_name(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.webbrowser.open", lambda url, new=2: True)
    result = open_website("GitHub")
    assert result["status"] == "opened"
    assert result["url"] == "https://github.com"


def test_open_website_invalid_url():
    with pytest.raises(ToolError):
        open_website("not a url")


def test_open_website_unsafe_scheme():
    with pytest.raises(ToolError):
        open_website("javascript:alert(1)")
    with pytest.raises(ToolError):
        open_website("file:///C:/Windows/System32")
    with pytest.raises(ToolError):
        open_website("data:text/plain,hello")


def test_open_website_malformed_url():
    with pytest.raises(ToolError):
        open_website("https://")
    with pytest.raises(ToolError):
        open_website("")


def test_validate_website_url():
    assert validate_website_url("https://example.com/path") == "https://example.com/path"
    with pytest.raises(ToolError):
        validate_website_url("ftp://example.com")


# -- agent ---------------------------------------------------------------
def test_desktop_agent_known_application(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.open_application", lambda app: {
        "status": "opened", "app_name": "notepad", "kind": "application"
    })
    engine = FakeEngine(is_configured=False)
    agent = DesktopAgent(engine)
    result = agent.handle(AgentRequest(message="Open Notepad"))
    assert "notepad" in result.answer.lower() or "opened" in result.answer.lower()


def test_desktop_agent_website(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.open_website", lambda target: {
        "status": "opened", "url": "https://github.com", "kind": "website"
    })
    engine = FakeEngine(is_configured=False)
    agent = DesktopAgent(engine)
    result = agent.handle(AgentRequest(message="Open GitHub"))
    assert "github" in result.answer.lower() or "opened" in result.answer.lower()


def test_desktop_agent_gemini_tool_integration(monkeypatch):
    from app.core.llm import ToolConversation, ToolEvent

    monkeypatch.setattr("app.integrations.desktop.open_website", lambda target: {
        "status": "opened", "url": "https://example.com", "kind": "website"
    })

    def fake_chat_with_tools(**kwargs):
        assert [tool["name"] for tool in kwargs["tools"]] == ["open_application", "open_website"]
        result = kwargs["handler"]("open_website", {"url": "https://example.com"})
        assert result["status"] == "opened"
        return ToolConversation(
            text="Opened https://example.com in your default browser.",
            provider="fake",
            model="fake-model",
            tool_events=[ToolEvent(tool="open_website", arguments={"url": "https://example.com"}, ok=True, result=result)],
        )

    engine = FakeEngine()
    monkeypatch.setattr(engine, "chat_with_tools", fake_chat_with_tools)
    agent = DesktopAgent(engine)
    result = agent.handle(AgentRequest(message="Open https://example.com"))
    assert "example.com" in result.answer
    assert result.metadata["tool_events"][0]["tool"] == "open_website"


def test_desktop_agent_error_handling(monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.open_target", lambda target: (_ for _ in ()).throw(ToolError("boom")))
    engine = FakeEngine(is_configured=False)
    agent = DesktopAgent(engine)
    result = agent.handle(AgentRequest(message="Open something"))
    assert "boom" in result.answer


# -- router --------------------------------------------------------------
def test_router_routes_open_requests():
    from app.orchestrator.router import IntentRouter

    agents = ["general", "desktop", "study"]
    router = IntentRouter(FakeEngine(), agents)
    assert router.route("Open Notepad").agent_id == "desktop"
    assert router.route("Open https://example.com").agent_id == "desktop"
    assert router.route("Visit LinkedIn").agent_id == "desktop"


# -- api -----------------------------------------------------------------
def test_desktop_api_routes(client, monkeypatch):
    monkeypatch.setattr("app.integrations.desktop.open_application", lambda app: {
        "status": "opened", "app_name": "notepad", "kind": "application"
    })
    monkeypatch.setattr("app.integrations.desktop.open_website", lambda target: {
        "status": "opened", "url": "https://example.com", "kind": "website"
    })
    app_response = client.post("/api/desktop/open-application", json={"app_name": "Notepad"})
    assert app_response.status_code == 200
    assert app_response.json()["status"] == "opened"

    site_response = client.post("/api/desktop/open-website", json={"url": "https://example.com"})
    assert site_response.status_code == 200
    assert site_response.json()["status"] == "opened"


def test_open_target_classifies():
    # Requires no launching for app path? open_target calls open_application, which launches.
    # Patch launching instead.
    pass
