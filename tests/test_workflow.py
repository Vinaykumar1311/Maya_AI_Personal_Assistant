"""CrewAI workflow tests (helpers and guards; no model calls)."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.errors import ConfigError, MayaError
from app.workflows.game_dev import GameWorkflow, extract_code, slugify


def test_slugify_makes_a_safe_folder_name():
    assert slugify("Make a Snake Game!") == "make-a-snake-game"
    assert slugify("") == "game"


def test_extract_code_reads_a_fenced_block():
    text = "Here is the game:\n```python\nprint('hi')\n```\nDone."
    assert extract_code(text) == "print('hi')"


def test_extract_code_returns_plain_text_unchanged():
    assert extract_code("print('hi')") == "print('hi')"


def test_workflow_reports_why_it_is_unavailable():
    # The reason depends on the environment: CrewAI may be absent, or the key may
    # be missing. Either way the workflow must refuse and explain the fix.
    workflow = GameWorkflow(Settings(gemini_api_key=""))
    ready, reason = workflow.available()
    assert ready is False
    assert "CrewAI is not installed" in reason or "GEMINI_API_KEY" in reason


def test_workflow_refuses_empty_idea():
    workflow = GameWorkflow(Settings(gemini_api_key="key"))
    with pytest.raises(MayaError):
        workflow.run("   ")


def test_workflow_refuses_when_dependencies_missing():
    workflow = GameWorkflow(Settings(gemini_api_key=""))
    with pytest.raises(ConfigError):
        workflow.run("snake game")
