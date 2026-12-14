"""CrewAI game development workflow: Designer -> Developer -> QA.

The crew writes three files into ``data/workspace/game_build/<slug>/``. The
generated game code is never executed: QA reviews it as text, and the API says
so, because running model-written code automatically would be unsafe and any
claim of "it runs" would be unverified.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import re
from typing import Any

from app.core.config import Settings, get_settings
from app.core.errors import ConfigError, MayaError
from app.core.prompts import GAME_DESIGNER, GAME_DEVELOPER, GAME_QA

logger = logging.getLogger(__name__)

_CODE_FENCE = re.compile(r"```(?:python)?\s*(?P<code>.*?)```", re.DOTALL)


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (slug or "game")[:48]


def extract_code(text: str) -> str:
    """Return the first fenced code block, or the whole text."""
    match = _CODE_FENCE.search(text or "")
    if match:
        return match.group("code").strip()
    return (text or "").strip()


class GameWorkflow:
    """Three CrewAI roles on one shared brief."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def available(self) -> tuple[bool, str]:
        if importlib.util.find_spec("crewai") is None:
            return False, "CrewAI is not installed. Run: pip install -r requirements-crewai.txt"
        if not self.settings.gemini_api_key:
            return False, "GEMINI_API_KEY is not configured."
        return True, ""

    def run(self, idea: str) -> dict[str, Any]:
        prompt = (idea or "").strip()
        if not prompt:
            raise MayaError("A game idea is needed.", kind="validation", status_code=400)
        ready, reason = self.available()
        if not ready:
            raise ConfigError(reason)

        from crewai import Agent, Crew, Process, Task
        from crewai import LLM

        # LiteLLM reads the key from the environment for the gemini/ prefix.
        os.environ.setdefault("GEMINI_API_KEY", self.settings.gemini_api_key)
        llm = LLM(
            model=f"gemini/{self.settings.gemini_model}",
            api_key=self.settings.gemini_api_key,
            temperature=0.4,
        )

        designer = Agent(
            role="Game Designer",
            goal="Write a small, buildable design brief for the requested game.",
            backstory=GAME_DESIGNER,
            llm=llm,
            verbose=False,
            allow_delegation=False,
        )
        developer = Agent(
            role="Python Game Developer",
            goal="Implement the design brief as one standard-library Python file.",
            backstory=GAME_DEVELOPER,
            llm=llm,
            verbose=False,
            allow_delegation=False,
        )
        qa = Agent(
            role="QA Engineer",
            goal="Review the game against the brief and report defects honestly.",
            backstory=GAME_QA,
            llm=llm,
            verbose=False,
            allow_delegation=False,
        )

        design_task = Task(
            description=(
                f"Game idea: {prompt}\n"
                "Write the design brief: goal, controls, core loop, entities, scoring "
                "and acceptance criteria. Standard library only."
            ),
            expected_output="A short Markdown design brief.",
            agent=designer,
        )
        build_task = Task(
            description=(
                "Implement the design brief as one Python file using only the standard "
                "library, with a keyboard control scheme. Return the code in one fenced block."
            ),
            expected_output="One complete Python file in a fenced code block.",
            agent=developer,
            context=[design_task],
        )
        review_task = Task(
            description=(
                "Review the implementation against the design brief. Report what works, "
                "defects with severity, missing acceptance criteria and a manual test "
                "checklist. You have not run the code; say so."
            ),
            expected_output="A Markdown QA report.",
            agent=qa,
            context=[design_task, build_task],
        )

        crew = Crew(
            agents=[designer, developer, qa],
            tasks=[design_task, build_task, review_task],
            process=Process.sequential,
            verbose=False,
        )
        try:
            crew.kickoff()
        except Exception as exc:
            logger.exception("CrewAI workflow failed")
            raise MayaError(
                f"The CrewAI workflow failed: {str(exc)[:200]}",
                kind="workflow",
                status_code=502,
            ) from exc

        outputs = [str(getattr(task, "output", "") or "") for task in crew.tasks]
        design = outputs[0] if len(outputs) > 0 else ""
        code = extract_code(outputs[1] if len(outputs) > 1 else "")
        review = outputs[2] if len(outputs) > 2 else ""

        target = self.settings.workspace_dir / "game_build" / slugify(prompt)
        target.mkdir(parents=True, exist_ok=True)
        files = {
            "design.md": design,
            "game.py": code,
            "qa_report.md": review,
        }
        for name, content in files.items():
            (target / name).write_text(content or "", encoding="utf-8")

        return {
            "idea": prompt,
            "output_dir": str(target),
            "files": list(files),
            "design": design,
            "code": code,
            "qa_report": review,
            "executed": False,
            "note": "The generated code was not executed. It is saved for review.",
        }
