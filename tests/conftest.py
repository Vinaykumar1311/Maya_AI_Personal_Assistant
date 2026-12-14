"""Test bootstrap.

Every test runs with an isolated data directory, no API keys and a fake LLM
engine, so the suite is fast, offline and deterministic.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

_TMP = tempfile.mkdtemp(prefix="maya-tests-")
os.environ["MAYA_DATA_DIR"] = _TMP

# Live tests (MAYA_LIVE=1) keep the real keys from the shell environment.
# Every other test runs with keys cleared, so nothing can call a real API.
if os.environ.get("MAYA_LIVE") != "1":
    for _name in ("GEMINI_API_KEY", "GROQ_API_KEY", "WEATHER_API_KEY", "TAVILY_API_KEY"):
        os.environ[_name] = ""
    # Keep the Google OAuth client file out of tests so the "not configured"
    # paths stay deterministic regardless of a local credentials.json.
    os.environ["GOOGLE_CREDENTIALS_FILE"] = str(Path(_TMP) / "missing-credentials.json")

import pytest  # noqa: E402

from tests.fakes import FakeEngine  # noqa: E402


@pytest.fixture()
def data_dir() -> Path:
    return Path(_TMP)


@pytest.fixture()
def fake_engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture()
def services(tmp_path, fake_engine):
    """Fresh services with an isolated database, vector store and fake engine."""
    from app.core.config import get_settings, reset_settings_cache
    from app.deps import build_services, reset_services, set_services
    from app.rag.store import HashEmbedder, RagStore
    from app.storage.db import Database

    reset_settings_cache()
    settings = get_settings()
    built = build_services(
        settings=settings,
        engine=fake_engine,
        db=Database(tmp_path / "test.db"),
        rag=RagStore(
            settings,
            embedder=HashEmbedder(),
            persist_dir=tmp_path / "chroma-test",
        ),
    )
    set_services(built)
    yield built
    reset_services()


@pytest.fixture()
def client(services):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
