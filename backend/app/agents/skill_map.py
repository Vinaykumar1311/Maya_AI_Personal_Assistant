"""Skill Map Agent: skill map, gap analysis and a learning roadmap.

The model returns JSON so the plan can be shown as a structured card and stored
with the message. It has no live market data, so the prompt forbids statistics.
"""

from __future__ import annotations

from typing import Any

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.errors import LLMError
from app.core.prompts import SKILL_MAP


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _named_items(value: Any) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for item in _as_list(value):
        if isinstance(item, dict):
            name = _as_text(item.get("name") or item.get("skill"))
            why = _as_text(item.get("why") or item.get("reason"))
            if name:
                items.append((name, why))
        elif isinstance(item, str) and item.strip():
            items.append((item.strip(), ""))
    return items


def render_plan(data: dict[str, Any]) -> str:
    """Turn the JSON plan into readable Markdown."""
    lines: list[str] = []
    role = _as_text(data.get("target_role")) or "your target role"
    lines.append(f"**Target role:** {role}")
    summary = _as_text(data.get("summary"))
    if summary:
        lines.append("")
        lines.append(summary)

    core = _named_items(data.get("core_skills"))
    if core:
        lines.append("")
        lines.append("**Core skills**")
        for name, why in core:
            lines.append(f"- **{name}**" + (f" — {why}" if why else ""))

    gaps = _named_items(data.get("gap_analysis"))
    if gaps:
        lines.append("")
        lines.append("**Gaps to close**")
        for name, why in gaps:
            lines.append(f"- **{name}**" + (f" — {why}" if why else ""))

    roadmap = _as_list(data.get("roadmap"))
    if roadmap:
        lines.append("")
        lines.append("**Roadmap**")
        for entry in roadmap:
            if not isinstance(entry, dict):
                continue
            phase = _as_text(entry.get("phase")) or "Phase"
            focus = _as_text(entry.get("focus"))
            lines.append("")
            lines.append(f"_{phase}_" + (f" — {focus}" if focus else ""))
            for action in _as_list(entry.get("actions")):
                text = _as_text(action)
                if text:
                    lines.append(f"- {text}")
            resources = [_as_text(item) for item in _as_list(entry.get("resources")) if _as_text(item)]
            if resources:
                lines.append(f"- Resources: {', '.join(resources)}")

    projects = _as_list(data.get("projects"))
    if projects:
        lines.append("")
        lines.append("**Portfolio projects**")
        for project in projects:
            if isinstance(project, dict):
                title = _as_text(project.get("title"))
                outcome = _as_text(project.get("outcome"))
                if title:
                    lines.append(f"- **{title}**" + (f" — {outcome}" if outcome else ""))
            elif isinstance(project, str) and project.strip():
                lines.append(f"- {project.strip()}")

    return "\n".join(lines).strip() or "The plan came back empty. Try a more specific target role."


class SkillMapAgent(BaseAgent):
    agent_id = "skill_map"
    label = "Skill Map Agent"
    description = "Builds a skill map, gap analysis and a phased learning roadmap for a target role."

    def handle(self, request: AgentRequest) -> AgentResult:
        prompt = (
            f"Request: {request.message.strip()}\n"
            "Build the skill map and roadmap now. Use only widely accepted skill "
            "information; do not include salaries or hiring statistics."
        )
        data = self.engine.json(system=SKILL_MAP, prompt=prompt)
        answer = render_plan(data)
        if not answer:
            raise LLMError("The skill map agent returned an empty plan.", kind="format")
        return self._result(
            self.agent_id,
            answer,
            metadata={"plan": data, "target_role": _as_text(data.get("target_role"))},
        )
