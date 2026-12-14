"""Gmail Agent.

Reads email in the connected account and answers about it. It never writes.

Two jobs:
- list or search email, with a short readable summary of each message;
- answer a question, or summarise a set of messages, with the existing Gemini
  engine, using only the fetched text.

Queries are built from the user's words: sender, keyword, unread flag and a
relative date range.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.errors import LLMError
from app.core.prompts import GMAIL_QUESTION, GMAIL_SUMMARY
from app.integrations.gmail_api import DEFAULT_LIMIT, MAX_RESULTS, EmailRecord, GmailClient

_SUMMARISE = re.compile(
    r"\b(?:summari[sz]e|summary|overview|catch me up|digest|recap|brief me)\b", re.IGNORECASE
)
_QUESTION_START = re.compile(
    r"^\s*(?:what|which|who|whom|when|where|why|how|did|do|does|is|are|was|were|any)\b",
    re.IGNORECASE,
)
_FROM = re.compile(r"\bfrom\s+(?P<who>\"[^\"]{1,60}\"|[\w.+-]+@[\w.-]+|\b[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,2})")
_KEYWORD = re.compile(r"\b(?:about|regarding|mentioning|containing|with keywords?)\s+(?P<what>.+)$", re.IGNORECASE)
_LAST_DAYS = re.compile(r"\b(?:last|past|previous)\s+(?P<count>\d{1,3})\s+(?P<unit>day|days|week|weeks|month|months)\b", re.IGNORECASE)
_TODAY = re.compile(r"\b(?:today|this morning|this afternoon|this evening)\b", re.IGNORECASE)
_THIS_WEEK = re.compile(r"\bthis week\b", re.IGNORECASE)
_UNREAD = re.compile(r"\bunread\b", re.IGNORECASE)

# Maya can only read mail. A request to write is refused before any API call.
_WRITE_REQUEST = re.compile(
    r"\b(?:reply|forward|draft)\b"
    r"|\bsend\b(?!\s+(?:me|us)\b)"
    r"|\b(?:delete|remove|archive|trash)\b"
    r"|\bmark\b[^.?]{0,25}\b(?:read|unread)\b",
    re.IGNORECASE,
)
_MAIL_WORD = re.compile(r"\b(?:e-?mails?|mails?|messages?|inbox|gmail)\b", re.IGNORECASE)

READ_ONLY_REFUSAL = (
    "Maya can only read Gmail. It cannot send, reply, forward, delete or change an "
    "email. I can show, search or summarise your email instead."
)

_FILLER = re.compile(
    r"\b(?:please|show|me|my|all|the|latest|recent|new|newest|inbox|in|emails?|mails?"
    r"|messages?|list|give|get|find|check|search|look|for|any|and|do|i|have|"
    r"summari[sz]e|summary|overview|catch|up|digest|recap|brief|about|regarding|"
    r"mentioning|containing|with|keywords?|from|today|this|week)\b",
    re.IGNORECASE,
)
QUESTION_WORDS = ("what", "which", "who", "whom", "when", "where", "why", "how", "did", "do", "does", "is", "are")


def detect_intent(message: str) -> str:
    """Return one of: summarize, question, search, latest."""
    text = (message or "").strip()
    if _SUMMARISE.search(text):
        return "summarize"
    if text.endswith("?") or _QUESTION_START.match(text):
        # "Do I have unread mail?" asks about mail, "Find unread mail" searches.
        if _UNREAD.search(text) and not text.endswith("?"):
            return "search"
        return "question"
    if _FROM.search(text) or _KEYWORD.search(text) or _LAST_DAYS.search(text) or _TODAY.search(text):
        return "search"
    if _THIS_WEEK.search(text) or _UNREAD.search(text):
        return "search"
    return "latest"


def build_query(message: str) -> str:
    """Turn a request into a Gmail search query. Empty string means "latest"."""
    text = (message or "").strip()
    parts: list[str] = []

    sender = _FROM.search(text)
    if sender:
        who = sender.group("who").strip().strip('"').strip()
        if who:
            parts.append(f'from:"{who}"')

    keyword = _KEYWORD.search(text)
    if keyword:
        what = keyword.group("what").strip(" .,!?")
        what = re.sub(r"\b(?:emails?|mails?|messages?)\b", "", what, flags=re.IGNORECASE)
        what = re.sub(r"\b(?:from|by)\s+\S+", "", what, flags=re.IGNORECASE)
        what = " ".join(what.split()).strip(" .,!?")
        if what:
            parts.append(f'"{what[:80]}"')

    days = _LAST_DAYS.search(text)
    if days:
        count = max(1, int(days.group("count")))
        unit = days.group("unit").lower()
        days_value = count * (7 if unit.startswith("week") else 30 if unit.startswith("month") else 1)
        parts.append(f"newer_than:{min(days_value, 3650)}d")
    elif _TODAY.search(text):
        parts.append("newer_than:1d")
    elif _THIS_WEEK.search(text):
        parts.append("newer_than:7d")

    if _UNREAD.search(text):
        parts.append("is:unread")

    return " ".join(parts).strip()


def extract_limit(message: str) -> int:
    match = re.search(r"\b(?:last|latest|recent|top)\s+(\d{1,3})\b", message or "", re.IGNORECASE)
    if match:
        return max(1, min(int(match.group(1)), MAX_RESULTS))
    return DEFAULT_LIMIT


def _when(record: EmailRecord) -> str:
    value = record.received_at
    if not value:
        return "date unknown"
    return value.replace("T", " ")[:16]


def format_listing(records: list[EmailRecord], *, heading: str) -> str:
    """Readable list that needs no model call."""
    lines = [f"**{heading}**", ""]
    for index, record in enumerate(records, start=1):
        who = f"{record.sender} <{record.sender_email}>" if record.sender_email else record.sender
        flag = " · unread" if record.unread else ""
        lines.append(f"{index}. **{record.subject}**")
        lines.append(f"   {who} · {_when(record)}{flag}")
        preview = record.preview()
        if preview:
            lines.append(f"   {preview}")
        lines.append("")
    return "\n".join(lines).strip()


def _blocks(records: list[EmailRecord], limit_chars: int = 12000) -> str:
    chunks: list[str] = []
    used = 0
    for index, record in enumerate(records, start=1):
        body = (record.body or record.snippet or "(no readable text)").strip()
        block = (
            f"[{index}] From: {record.sender} <{record.sender_email}>\n"
            f"Subject: {record.subject}\n"
            f"Received: {record.received_at or 'unknown'}\n"
            f"Body:\n{body[:2500]}"
        )
        if used + len(block) > limit_chars:
            break
        chunks.append(block)
        used += len(block)
    return "\n\n".join(chunks)


class GmailAgent(BaseAgent):
    agent_id = "gmail"
    label = "Gmail Assistant"
    description = "Reads and searches email in the connected Gmail account (read-only)."

    def __init__(self, engine, gmail: GmailClient) -> None:
        super().__init__(engine)
        self.gmail = gmail

    def available(self) -> tuple[bool, str]:
        return self.gmail.available()

    def handle(self, request: AgentRequest) -> AgentResult:
        if _WRITE_REQUEST.search(request.message) and _MAIL_WORD.search(request.message):
            return self._result(
                self.agent_id,
                READ_ONLY_REFUSAL,
                metadata={"refused": "write", "read_only": True},
            )

        ready, reason = self.available()
        if not ready:
            return self._result(self.agent_id, reason, metadata={"connected": False})


        intent = detect_intent(request.message)
        query = build_query(request.message)
        limit = extract_limit(request.message)

        records = self.gmail.search(query, limit) if query else self.gmail.latest(limit)
        if not records:
            return self._result(
                self.agent_id,
                self._empty_answer(query),
                metadata={"query": query, "result_count": 0, "intent": intent},
            )

        metadata: dict[str, Any] = {
            "query": query,
            "intent": intent,
            "result_count": len(records),
            "emails": [record.as_dict() for record in records],
        }

        if intent in {"summarize", "question"}:
            answer = self._answer_with_model(request, records, intent)
            metadata["model_answer"] = bool(answer)
            return self._result(
                self.agent_id,
                answer,
                sources=[f"{record.subject} — {record.sender}" for record in records],
                metadata=metadata,
            )

        heading = f"{len(records)} email(s) for “{query}”" if query else f"{len(records)} latest email(s)"
        return self._result(
            self.agent_id,
            format_listing(records, heading=heading),
            sources=[f"{record.subject} — {record.sender}" for record in records],
            metadata=metadata,
        )

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _empty_answer(query: str) -> str:
        if query:
            return (
                f"No email matched **{query}**. Try a different sender, keyword or date range."
            )
        return "The connected inbox returned no email."

    def _answer_with_model(
        self, request: AgentRequest, records: list[EmailRecord], intent: str
    ) -> str:
        system = GMAIL_SUMMARY if intent == "summarize" else GMAIL_QUESTION
        task = (
            "Summarise these emails."
            if intent == "summarize"
            else f"Question: {request.message.strip()}"
        )
        prompt = (
            f"{task}\n"
            f"Emails read: {len(records)}\n\n"
            f"{_blocks(records)}\n\n"
            "Answer using only these emails."
        )
        try:
            response = self.generate(system=system, prompt=prompt, temperature=0.2)
            text = response.text.strip()
            if text:
                return text
        except LLMError:
            pass
        note = (
            "I could not reach the model, so here are the emails themselves.\n\n"
            if intent == "summarize"
            else "I could not reach the model, so here are the emails that matched.\n\n"
        )
        return note + format_listing(records, heading=f"{len(records)} email(s)")


def emails_json(records: list[EmailRecord]) -> str:
    """Small helper used by tests and debugging."""
    return json.dumps([record.as_dict() for record in records], ensure_ascii=False)
