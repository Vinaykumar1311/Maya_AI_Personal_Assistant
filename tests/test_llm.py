"""LLM engine tests: JSON parsing, fallback and error handling (mocked)."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.errors import ConfigError, LLMError
from app.core.llm import LLMEngine, LLMResponse, parse_json_object


class StubProvider:
    def __init__(self, provider_id: str, *, text: str = "", error: Exception | None = None) -> None:
        self.provider_id = provider_id
        self._text = text
        self._error = error
        self.calls = 0

    def configured(self) -> bool:
        return True

    def generate(self, *, system, messages, temperature, json_mode):
        self.calls += 1
        if self._error is not None:
            raise self._error
        return LLMResponse(text=self._text, provider=self.provider_id, model="stub")


def _engine(settings: Settings | None = None) -> LLMEngine:
    return LLMEngine(settings or Settings(gemini_api_key="", groq_api_key=""))


def test_parse_plain_json():
    assert parse_json_object('{"agent": "study"}') == {"agent": "study"}


def test_parse_fenced_json():
    assert parse_json_object('```json\n{"agent": "job"}\n```') == {"agent": "job"}


def test_parse_json_inside_text():
    assert parse_json_object('Here you go: {"confidence": 0.4} done') == {"confidence": 0.4}


def test_parse_invalid_json_returns_none():
    assert parse_json_object("not json at all") is None
    assert parse_json_object("") is None


def test_primary_provider_is_used():
    engine = _engine()
    primary = StubProvider("gemini", text="hello")
    engine.primary = primary
    engine.fallback = None
    assert engine.text(system="s", prompt="p") == "hello"
    assert primary.calls == 1


def test_fallback_provider_runs_after_rate_limit():
    engine = _engine()
    engine.primary = StubProvider("gemini", error=LLMError("slow down", kind="rate_limit"))
    fallback = StubProvider("groq", text="from fallback")
    engine.fallback = fallback
    assert engine.text(system="s", prompt="p") == "from fallback"
    assert fallback.calls == 1


def test_auth_error_does_not_try_fallback():
    engine = _engine()
    engine.primary = StubProvider("gemini", error=LLMError("bad key", kind="auth"))
    fallback = StubProvider("groq", text="from fallback")
    engine.fallback = fallback
    with pytest.raises(LLMError) as excinfo:
        engine.text(system="s", prompt="p")
    assert excinfo.value.kind == "auth"
    assert fallback.calls == 0


def test_no_provider_configured_raises_config_error():
    engine = _engine()


    class Unconfigured(StubProvider):
        def configured(self) -> bool:
            return False

    engine.primary = Unconfigured("gemini")
    engine.fallback = None
    with pytest.raises(ConfigError):
        engine.text(system="s", prompt="p")


def test_invalid_json_mode_response_raises_format_error():
    engine = _engine()
    engine.primary = StubProvider("gemini", text="I cannot answer in JSON")
    engine.fallback = None
    with pytest.raises(LLMError) as excinfo:
        engine.json(system="s", prompt="p")
    assert excinfo.value.kind == "format"


def test_status_reports_configured_flag():
    engine = _engine()
    engine.primary = StubProvider("gemini")
    engine.fallback = None
    assert engine.status()[0]["configured"] is True
