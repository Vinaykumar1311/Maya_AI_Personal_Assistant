"""Interview Assistant: a five-question mock interview per conversation.

The session lives in SQLite, so the interview survives a page reload. Each user
message is treated as the answer to the previous question.
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.prompts import INTERVIEW
from app.storage.db import Database

MAX_QUESTIONS = 5

_TOPIC_PATTERNS = (
    re.compile(
        r"(?:prepare|practice|mock|help|ready)\b[^.]*?\bfor\s+(?:an?\s+|the\s+)?"
        r"(?P<topic>[\w+#./ -]{2,40}?)\s+interview",
        re.IGNORECASE,
    ),
    re.compile(r"(?P<topic>[\w+#./ -]{2,40}?)\s+interview", re.IGNORECASE),
)

_LEVEL_RE = re.compile(r"\b(beginner|fresher|junior|intermediate|senior|advanced|expert)\b", re.IGNORECASE)
_LEVEL_MAP = {
    "beginner": "beginner",
    "fresher": "beginner",
    "junior": "beginner",
    "intermediate": "intermediate",
    "senior": "advanced",
    "advanced": "advanced",
    "expert": "advanced",
}

_STRIP_TOPIC = re.compile(
    r"\b(?:please|now|start|begin|let'?s|i\s+am|i'm|me|a|an|the|new|new\s+session"
    r"|mock|practice|practise|technical|job|first|good|quick|short|full)\b",
    re.IGNORECASE,
)

_NOT_A_TOPIC = {"", "mock", "practice", "technical", "job", "general", "interview"}


def parse_topic(message: str) -> str:
    text = (message or "").strip()
    for pattern in _TOPIC_PATTERNS:
        match = pattern.search(text)
        if match:
            topic = _STRIP_TOPIC.sub(" ", match.group("topic")).strip(" .,-")
            if topic and len(topic) > 1 and topic.lower() not in _NOT_A_TOPIC:
                return topic[:60]
    return "general software engineering"


def parse_level(message: str) -> str:
    match = _LEVEL_RE.search(message or "")
    if not match:
        return "intermediate"
    return _LEVEL_MAP.get(match.group(1).lower(), "intermediate")


def _score(value: Any) -> int:
    try:
        return max(1, min(int(value), 10))
    except (TypeError, ValueError):
        return 0


class InterviewAgent(BaseAgent):
    agent_id = "interview"
    label = "Interview Assistant"
    description = "Runs a five-question mock interview and scores each answer."

    def __init__(self, engine, db: Database) -> None:
        super().__init__(engine)
        self.db = db

    def handle(self, request: AgentRequest) -> AgentResult:
        conversation_id = request.conversation_id
        session = self.db.get_active_interview(conversation_id) if conversation_id else None

        if session is None:
            return self._start(request)

        turns: list[dict[str, Any]] = list(session.get("turns") or [])
        if turns:
            # The message is the answer to the question that is open.
            turns[-1]["answer"] = request.message.strip()
        else:
            turns.append({"question": "", "answer": request.message.strip()})
        return self._continue(session, turns)

    # -- start ----------------------------------------------------------
    def _start(self, request: AgentRequest) -> AgentResult:
        topic = parse_topic(request.message)
        level = parse_level(request.message)
        data = self.engine.json(
            system=INTERVIEW,
            prompt=(
                f"Start a mock interview.\nTopic: {topic}\nLevel: {level}\n"
                "This is the first turn. Return feedback as an empty string, score 0, "
                "done false, summary empty, and the first interview question in next_question."
            ),
        )
        question = str(data.get("next_question") or "").strip()
        if not question:
            question = f"To begin, tell me how you would describe your experience with {topic}."

        session = self.db.create_interview(request.conversation_id, topic, level)
        self.db.update_interview(
            session["id"],
            turns=[{"question": question, "answer": ""}],
            status="active",
        )
        answer = (
            f"**Mock interview: {topic} ({level})**\n\n"
            f"**Question 1 of {MAX_QUESTIONS}:** {question}\n\n"
            "Answer in your own words. I will score it and ask the next question."
        )
        return self._result(
            self.agent_id,
            answer,
            metadata={"topic": topic, "level": level, "question_number": 1, "session_id": session["id"]},
        )

    # -- continue -------------------------------------------------------
    def _continue(self, session: dict[str, Any], turns: list[dict[str, Any]]) -> AgentResult:
        transcript = "\n\n".join(
            f"Q: {turn.get('question', '')}\nA: {turn.get('answer') or '(no answer)'}" for turn in turns
        )
        asked = len(turns)
        data = self.engine.json(
            system=INTERVIEW,
            prompt=(
                f"Topic: {session['topic']}\nLevel: {session['level']}\n"
                f"Questions asked so far: {asked} of {MAX_QUESTIONS}.\n\n"
                f"Interview so far:\n{transcript}\n\n"
                "Score the user's last answer, give feedback on it, and ask the next "
                "question. If this was the final question, set done true and write the summary."
            ),
        )

        feedback = str(data.get("feedback") or "").strip()
        score = _score(data.get("score"))
        next_question = str(data.get("next_question") or "").strip()
        done = bool(data.get("done")) or asked >= MAX_QUESTIONS or not next_question
        summary = str(data.get("summary") or "").strip()

        turns[-1]["feedback"] = feedback
        turns[-1]["score"] = score

        if not done:
            turns.append({"question": next_question, "answer": ""})

        scored = [turn["score"] for turn in turns if turn.get("score")]
        average = round(sum(scored) / len(scored), 1) if scored else None
        self.db.update_interview(
            session["id"],
            turns=turns,
            status="completed" if done else "active",
        )

        lines: list[str] = []
        if feedback or score:
            lines.append("**Feedback**")
            if feedback:
                lines.append(feedback)
            if score:
                lines.append(f"**Score:** {score}/10")
        if done:
            lines.append("")
            lines.append("**Interview complete**")
            if summary:
                lines.append(summary)
            if average is not None:
                lines.append(f"**Average score:** {average}/10")
            lines.append("Start a new interview any time: say “start a Java interview”.")
        else:
            lines.append("")
            lines.append(f"**Question {asked + 1} of {MAX_QUESTIONS}:** {next_question}")

        return self._result(
            self.agent_id,
            "\n".join(lines).strip(),
            metadata={
                "session_id": session["id"],
                "topic": session["topic"],
                "level": session["level"],
                "question_number": asked if done else asked + 1,
                "done": done,
                "score": score,
                "average_score": average,
            },
        )
