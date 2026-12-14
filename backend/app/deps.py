"""Service wiring.

One place builds the engine, agents, router and service. Tests can replace any
part of it with ``build_services`` overrides or ``reset_services()``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agents.calendar_agent import CalendarAgent
from app.agents.desktop import DesktopAgent
from app.agents.document import DocumentAgent
from app.agents.general import GeneralAgent
from app.agents.gmail import GmailAgent
from app.agents.interview import InterviewAgent
from app.agents.job import JobAgent
from app.agents.skill_map import SkillMapAgent
from app.agents.study import StudyAgent
from app.agents.weather import WeatherAgent
from app.core.config import Settings, get_settings
from app.core.llm import LLMEngine
from app.integrations.calendar_api import CalendarClient
from app.integrations.google_auth import GoogleAuth
from app.integrations.gmail_api import GmailClient
from app.integrations.search import SearchClient
from app.integrations.weather_api import WeatherClient
from app.mcp_client.client import McpManager
from app.orchestrator.router import IntentRouter
from app.orchestrator.service import ChatService
from app.rag.store import RagStore
from app.storage.db import Database
from app.workflows.game_dev import GameWorkflow

AGENT_ORDER = ["general", "desktop", "study", "skill_map", "job", "weather", "document", "interview", "gmail", "calendar"]


@dataclass
class Services:
    settings: Settings
    engine: LLMEngine
    db: Database
    rag: RagStore
    weather: WeatherClient
    search: SearchClient
    google_auth: GoogleAuth
    gmail: GmailClient
    calendar: CalendarClient
    mcp: McpManager
    agents: dict[str, Any]
    router: IntentRouter
    service: ChatService
    workflow: GameWorkflow


_services: Services | None = None


def build_services(
    *,
    settings: Settings | None = None,
    engine: LLMEngine | None = None,
    db: Database | None = None,
    rag: RagStore | None = None,
) -> Services:
    settings = settings or get_settings()
    settings.ensure_directories()
    engine = engine or LLMEngine(settings)
    db = db or Database(settings.database_path)
    rag = rag or RagStore(settings)
    weather = WeatherClient(settings)
    search = SearchClient(settings)
    google_auth = GoogleAuth(settings)
    gmail = GmailClient(settings, google_auth)
    calendar = CalendarClient(settings, google_auth)
    mcp = McpManager()

    agents: dict[str, Any] = {
        "general": GeneralAgent(engine),
        "desktop": DesktopAgent(engine),
        "study": StudyAgent(engine),
        "skill_map": SkillMapAgent(engine),
        "job": JobAgent(engine, search),
        "weather": WeatherAgent(engine, weather),
        "document": DocumentAgent(engine, rag, db),
        "interview": InterviewAgent(engine, db),
        "gmail": GmailAgent(engine, gmail),
        "calendar": CalendarAgent(engine, calendar, db, settings),
    }
    ordered = {agent_id: agents[agent_id] for agent_id in AGENT_ORDER if agent_id in agents}
    router = IntentRouter(engine, list(ordered.keys()))
    service = ChatService(db=db, router=router, agents=ordered, settings=settings)
    workflow = GameWorkflow(settings)
    return Services(
        settings=settings,
        engine=engine,
        db=db,
        rag=rag,
        weather=weather,
        search=search,
        google_auth=google_auth,
        gmail=gmail,
        calendar=calendar,
        mcp=mcp,
        agents=ordered,
        router=router,
        service=service,
        workflow=workflow,
    )


def get_services() -> Services:
    global _services
    if _services is None:
        _services = build_services()
    return _services


def set_services(services: Services) -> None:
    global _services
    _services = services


def reset_services() -> None:
    global _services
    _services = None
