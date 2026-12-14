"""Agent tests. Every external call is mocked."""

from __future__ import annotations

import httpx
import pytest

from app.agents.base import AgentRequest
from app.agents.document import DocumentAgent
from app.agents.interview import InterviewAgent, parse_level, parse_topic
from app.agents.job import JobAgent, build_query
from app.agents.skill_map import SkillMapAgent, render_plan
from app.agents.study import StudyAgent, detect_level
from app.agents.weather import WeatherAgent, extract_location
from app.core.config import Settings
from app.core.errors import ConfigError
from app.integrations.search import SearchClient
from app.integrations.weather_api import WeatherClient
from tests.fakes import FakeEngine

WEATHER_PAYLOAD = {
    "name": "Bengaluru",
    "sys": {"country": "IN"},
    "weather": [{"description": "scattered clouds"}],
    "main": {"temp": 27.4, "feels_like": 28.1, "humidity": 61},
    "wind": {"speed": 3.2},
}


def _http_client(payload, status: int = 200, capture: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if capture is not None:
            capture.append(str(request.url))
        return httpx.Response(status, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handler))


# -- study ---------------------------------------------------------------
def test_study_detects_level():
    assert detect_level("explain backpropagation for a beginner") == "beginner"
    assert detect_level("explain backpropagation at advanced level") == "advanced"
    assert detect_level("explain backpropagation") == "beginner"


def test_study_agent_returns_answer_and_level():
    agent = StudyAgent(FakeEngine(text="Neural networks learn patterns."))
    result = agent.handle(AgentRequest(message="Explain neural networks, advanced"))
    assert result.agent == "study"
    assert "Neural networks" in result.answer
    assert result.metadata["level"] == "advanced"


# -- skill map -----------------------------------------------------------
PLAN = {
    "target_role": "AI Engineer",
    "summary": "A focused path.",
    "core_skills": [{"name": "Python", "why": "core language"}],
    "gap_analysis": [{"name": "MLOps", "why": "needed for deployment"}],
    "roadmap": [
        {"phase": "Phase 1", "focus": "Foundations", "actions": ["Learn Python"], "resources": ["Docs"]}
    ],
    "projects": [{"title": "RAG app", "outcome": "real answers"}],
}


def test_skill_map_renders_plan():
    agent = SkillMapAgent(FakeEngine(json_replies=[PLAN]))
    result = agent.handle(AgentRequest(message="roadmap to become an AI engineer"))
    assert "AI Engineer" in result.answer
    assert "MLOps" in result.answer
    assert "Phase 1" in result.answer
    assert result.metadata["plan"]["target_role"] == "AI Engineer"


def test_skill_map_handles_missing_keys():
    assert render_plan({}) .startswith("**Target role:**")
    assert render_plan({"roadmap": ["not a dict"]}).strip() != ""


# -- job -----------------------------------------------------------------
def test_build_query_adds_jobs_word():
    assert build_query("Python developer in Bengaluru") == "Python developer in Bengaluru jobs"
    assert build_query("find me python developer jobs") == "python developer jobs"


def test_job_agent_uses_real_search_results():
    settings = Settings(tavily_api_key="test-key")
    payload = {
        "results": [
            {"title": "Python Developer", "url": "https://example.com/job/1", "content": "Django role"},
            {"title": "Backend Engineer", "url": "https://example.com/job/2", "content": "FastAPI"},
        ]
    }
    agent = JobAgent(
        FakeEngine(text="Two real listings."),
        SearchClient(settings, client=_http_client(payload)),
    )
    result = agent.handle(AgentRequest(message="Find Python developer jobs"))
    assert result.answer == "Two real listings."
    assert result.sources == ["https://example.com/job/1", "https://example.com/job/2"]
    assert result.metadata["result_count"] == 2


def test_job_agent_without_key_explains_what_is_missing():
    agent = JobAgent(FakeEngine(), SearchClient(Settings(tavily_api_key="")))
    assert agent.available()[0] is False
    with pytest.raises(ConfigError):
        agent.handle(AgentRequest(message="find python jobs"))


def test_job_agent_with_no_results_is_honest():
    agent = JobAgent(FakeEngine(), SearchClient(Settings(tavily_api_key="k"), client=_http_client({"results": []})))
    result = agent.handle(AgentRequest(message="find COBOL jobs"))
    assert "found no listings" in result.answer
    assert result.sources == []


# -- weather -------------------------------------------------------------
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("What is the weather in Bengaluru?", "Bengaluru"),
        ("weather in New York today", "New York"),
        ("Bengaluru weather", "Bengaluru"),
        ("Tell me a joke", ""),
        ("Explain weather patterns", ""),
    ],
)
def test_extract_location(message, expected):
    assert extract_location(message) == expected


def test_weather_agent_returns_card_data():
    settings = Settings(weather_api_key="test-key")
    agent = WeatherAgent(FakeEngine(text="It is mild in Bengaluru."), WeatherClient(settings, client=_http_client(WEATHER_PAYLOAD)))
    result = agent.handle(AgentRequest(message="weather in Bengaluru"))
    assert result.answer == "It is mild in Bengaluru."
    assert result.metadata["weather"]["temperature_c"] == 27.4
    assert result.metadata["weather"]["humidity"] == 61


def test_weather_agent_asks_for_a_city():
    agent = WeatherAgent(FakeEngine(), WeatherClient(Settings(weather_api_key="k")))
    result = agent.handle(AgentRequest(message="is it going to rain"))
    assert "Which city" in result.answer
    assert result.metadata["location"] == ""


def test_weather_falls_back_to_template_when_model_fails():
    from app.core.errors import LLMError

    settings = Settings(weather_api_key="test-key")
    engine = FakeEngine()
    engine.generate = lambda **kwargs: (_ for _ in ()).throw(LLMError("no model", kind="outage"))
    agent = WeatherAgent(engine, WeatherClient(settings, client=_http_client(WEATHER_PAYLOAD)))
    result = agent.handle(AgentRequest(message="weather in Bengaluru"))
    assert "Bengaluru" in result.answer
    assert "27" in result.answer


def test_weather_client_reports_bad_key():
    settings = Settings(weather_api_key="bad")
    client = WeatherClient(settings, client=_http_client({"message": "invalid"}, status=401))
    with pytest.raises(ConfigError):
        client.current("Bengaluru")


def test_weather_client_reports_unknown_city():
    settings = Settings(weather_api_key="good")
    client = WeatherClient(settings, client=_http_client({"message": "city not found"}, status=404))
    from app.core.errors import ToolError

    with pytest.raises(ToolError) as excinfo:
        client.current("Atlantis")
    assert "Atlantis" in excinfo.value.message


# -- document ------------------------------------------------------------
def test_document_agent_without_documents(services):
    agent = DocumentAgent(FakeEngine(), services.rag, services.db)
    result = agent.handle(AgentRequest(message="summarise this pdf"))
    assert "Upload a PDF" in result.answer


def test_document_agent_cites_pages(services):
    from app.rag.ingest import PdfChunk

    services.db.save_document(
        document_id="doc1", filename="notes.pdf", pages=1, chunks=1, size_bytes=10
    )
    services.rag.add_chunks(
        document_id="doc1",
        filename="notes.pdf",
        chunks=[PdfChunk(index=0, page=3, text="Neural networks learn from data.")],
    )
    agent = DocumentAgent(FakeEngine(text="They learn from data [1]."), services.rag, services.db)
    result = agent.handle(AgentRequest(message="How do neural networks learn?"))
    assert result.answer == "They learn from data [1]."
    assert result.sources == ["notes.pdf p.3"]
    assert result.metadata["chunks"][0]["page"] == 3


def test_document_agent_handles_empty_store(services):
    services.db.save_document(document_id="doc2", filename="empty.pdf", pages=1, chunks=0, size_bytes=5)
    agent = DocumentAgent(FakeEngine(), services.rag, services.db)

    class EmptyRag:
        def query(self, *args, **kwargs):
            return []

    agent.rag = EmptyRag()
    result = agent.handle(AgentRequest(message="what is this about"))
    assert "found no relevant text" in result.answer


# -- interview -----------------------------------------------------------
def test_parse_interview_topic_and_level():
    assert parse_topic("Prepare me for a Java interview") == "Java"
    assert parse_topic("start a mock interview") == "general software engineering"
    assert parse_level("senior python interview") == "advanced"
    assert parse_level("python interview") == "intermediate"


def test_interview_start_then_answer(services, fake_engine):
    conversation = services.db.create_conversation("interview")
    fake_engine.json_replies = [
        {
            "feedback": "",
            "score": 0,
            "next_question": "What is a class in Java?",
            "done": False,
            "summary": "",
        },
        {
            "feedback": "Clear answer, add an example.",
            "score": 7,
            "next_question": "What is inheritance?",
            "done": False,
            "summary": "",
        },
    ]
    agent = InterviewAgent(fake_engine, services.db)

    first = agent.handle(AgentRequest(message="start a Java interview", conversation_id=conversation["id"]))
    assert first.metadata["question_number"] == 1
    assert "What is a class in Java?" in first.answer

    second = agent.handle(AgentRequest(message="A class is a blueprint.", conversation_id=conversation["id"]))
    assert second.metadata["score"] == 7
    assert "Question 2 of 5" in second.answer
    assert services.db.get_active_interview(conversation["id"]) is not None


def test_interview_finishes_after_last_question(services, fake_engine):
    conversation = services.db.create_conversation("interview")
    session = services.db.create_interview(conversation["id"], "Python", "beginner")
    turns = [{"question": f"Q{index}", "answer": "A"} for index in range(4)]
    services.db.update_interview(session["id"], turns=turns)
    fake_engine.json_replies = [
        {
            "feedback": "Good.",
            "score": 8,
            "next_question": "",
            "done": True,
            "summary": "Solid basics, work on testing.",
        }
    ]
    agent = InterviewAgent(fake_engine, services.db)
    result = agent.handle(AgentRequest(message="my last answer", conversation_id=conversation["id"]))
    assert result.metadata["done"] is True
    assert "Interview complete" in result.answer
    assert "Solid basics" in result.answer
