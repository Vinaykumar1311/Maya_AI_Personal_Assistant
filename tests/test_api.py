"""API tests through the FastAPI test client (fake LLM, no external calls)."""

from __future__ import annotations

import pytest

from app.core.errors import ConfigError
from tests.pdf_factory import make_pdf


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_settings_lists_agents_and_features(client):
    body = client.get("/api/settings").json()
    assert {agent["id"] for agent in body["agents"]} >= {"study", "weather", "document", "interview"}
    assert body["features"]["mcp_servers"] >= 1
    assert "gemini" in body["providers"]


def test_chat_routes_and_persists(client):
    response = client.post("/api/chat", json={"message": "Explain neural networks."})
    assert response.status_code == 200
    body = response.json()
    assert body["agent"] == "study"
    assert body["routing"]["method"] == "rules"
    assert body["answer"] == "Fake answer."
    assert body["conversation_id"]

    messages = client.get(f"/api/conversations/{body['conversation_id']}/messages").json()["messages"]
    assert [item["role"] for item in messages] == ["user", "assistant"]
    assert messages[1]["agent"] == "study"


def test_interview_session_keeps_routing_after_the_first_question(client, fake_engine):
    fake_engine.json_replies = [
        {"next_question": "What is a class?", "feedback": "", "score": 0, "done": False, "summary": ""},
        {"next_question": "What is inheritance?", "feedback": "Good.", "score": 6, "done": False, "summary": ""},
    ]
    first = client.post("/api/chat", json={"message": "start a Java interview"}).json()
    assert first["agent"] == "interview"

    second = client.post(
        "/api/chat",
        json={"message": "A class is a blueprint for objects.", "conversation_id": first["conversation_id"]},
    ).json()
    assert second["agent"] == "interview"
    assert second["routing"]["method"] == "session"
    assert "Question 2 of 5" in second["answer"]


def test_chat_with_manual_agent(client):
    body = client.post("/api/chat", json={"message": "What is the weather?", "agent": "study"}).json()
    assert body["agent"] == "study"
    assert body["routing"]["method"] == "manual"


def test_chat_rejects_unknown_agent(client):
    response = client.post("/api/chat", json={"message": "hello", "agent": "nope"})
    assert response.status_code == 400
    assert response.json()["kind"] == "routing"


def test_chat_rejects_empty_message(client):
    response = client.post("/api/chat", json={"message": ""})
    assert response.status_code == 422


def test_conversation_list_and_delete(client):
    created = client.post("/api/chat", json={"message": "Explain recursion."}).json()["conversation_id"]
    listed = client.get("/api/conversations").json()["conversations"]
    assert any(item["id"] == created for item in listed)

    deleted = client.delete(f"/api/conversations/{created}")
    assert deleted.status_code == 200
    assert client.get(f"/api/conversations/{created}/messages").status_code == 404


def test_weather_route_without_key_returns_clear_error(client):
    response = client.post("/api/weather", json={"location": "Bengaluru"})
    assert response.status_code == 503
    assert response.json()["kind"] == "config"
    assert "WEATHER_API_KEY" in response.json()["error"]


def test_document_upload_rejects_non_pdf(client):
    response = client.post(
        "/api/documents",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 400


def test_document_upload_rejects_a_file_that_is_not_a_pdf(client):
    response = client.post(
        "/api/documents",
        files={"file": ("fake.pdf", b"this is not a pdf", "application/pdf")},
    )
    assert response.status_code == 400
    assert "not a valid PDF" in response.json()["detail"]


def test_document_upload_rejects_a_large_file(client):
    payload = b"%PDF-1.4\n" + b"0" * (20 * 1024 * 1024 + 10)
    response = client.post(
        "/api/documents",
        files={"file": ("big.pdf", payload, "application/pdf")},
    )
    assert response.status_code == 413


def test_document_upload_and_delete(client, services):
    response = client.post(
        "/api/documents",
        files={"file": ("ml.pdf", make_pdf("Gradient descent minimises a loss function"), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    document = response.json()["document"]
    assert document["pages"] == 1
    assert document["chunks"] >= 1

    listed = client.get("/api/documents").json()
    assert listed["documents"][0]["filename"] == "ml.pdf"
    assert listed["chunks_indexed"] >= 1

    assert client.delete(f"/api/documents/{document['id']}").status_code == 200
    assert client.get("/api/documents").json()["documents"] == []


def test_document_question_uses_the_index(client, services):
    client.post(
        "/api/documents",
        files={"file": ("rag.pdf", make_pdf("Retrieval augmented generation improves answers"), "application/pdf")},
    )
    body = client.post(
        "/api/chat",
        json={"message": "What does retrieval augmented generation do?", "agent": "document"},
    ).json()
    assert body["agent"] == "document"
    assert body["sources"]
    assert "p.1" in body["sources"][0]


def test_mcp_servers_are_listed(client):
    body = client.get("/api/mcp/servers").json()
    assert body["servers"][0]["name"] == "maya-tools"


def test_game_workflow_status_is_reported(client):
    body = client.get("/api/workflows/game/status").json()
    assert "available" in body
    if not body["available"]:
        assert body["reason"]


def test_game_workflow_without_key_is_refused(services):
    with pytest.raises(ConfigError):
        services.workflow.run("make a snake game")
