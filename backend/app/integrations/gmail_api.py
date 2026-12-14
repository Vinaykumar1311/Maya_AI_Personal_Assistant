"""Gmail read-only client.

Only three Gmail methods are used: ``messages.list``, ``messages.get`` and
``users.getProfile``. Nothing in this module can send, reply, forward, delete,
change a label or change the read state of a message.

The API shape is normalised into :class:`EmailRecord`, so the agent, the routes
and the UI all read the same fields.
"""

from __future__ import annotations

import base64
import binascii
import logging
import re
from dataclasses import dataclass, field
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Iterator

from app.core.config import Settings
from app.core.errors import ConfigError, ToolError
from app.integrations.google_auth import GoogleAuth, GoogleAuthError

logger = logging.getLogger(__name__)

MAX_BODY_CHARS = 4000
MAX_PREVIEW_CHARS = 300
MAX_RESULTS = 25
DEFAULT_LIMIT = 5
_MESSAGE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_WHITESPACE = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
_TAGS = re.compile(r"<[^>]+>")


@dataclass
class EmailRecord:
    """One email, already parsed and capped in size."""

    id: str
    thread_id: str = ""
    sender: str = ""
    sender_email: str = ""
    subject: str = "(no subject)"
    received_at: str = ""
    snippet: str = ""
    body: str = ""
    body_truncated: bool = False
    unread: bool = False
    labels: list[str] = field(default_factory=list)

    def preview(self, limit: int = MAX_PREVIEW_CHARS) -> str:
        text = (self.body or self.snippet or "").strip()
        if len(text) <= limit:
            return text
        return text[:limit].rstrip() + "…"

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "sender": self.sender,
            "sender_email": self.sender_email,
            "subject": self.subject,
            "received_at": self.received_at,
            "snippet": self.snippet,
            "preview": self.preview(),
            "body": self.body,
            "body_truncated": self.body_truncated,
            "unread": self.unread,
        }


# -- parsing helpers ----------------------------------------------------
class _HtmlToText(HTMLParser):
    _SKIP = {"script", "style", "head", "title"}
    _BLOCK = {
        "p", "div", "br", "li", "tr", "td", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "blockquote", "hr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skipping += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skipping:
            self._skipping -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)


def html_to_text(value: str) -> str:
    """Turn an HTML email body into plain text. Never raises."""
    if not value:
        return ""
    parser = _HtmlToText()
    try:
        parser.feed(value)
        parser.close()
        text = "".join(parser.parts)
    except Exception:  # a badly broken document still must not break the request
        text = _TAGS.sub(" ", value)
    text = _WHITESPACE.sub(" ", text)
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


def decode_header_value(value: str) -> str:
    """Decode RFC 2047 headers such as ``=?utf-8?q?...?=``."""
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except (UnicodeDecodeError, LookupError, ValueError):
        return value.strip()


def decode_body_data(data: str) -> str:
    """Decode Gmail's base64url body data."""
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError, TypeError):
        return ""
    for encoding in ("utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _to_iso(value: str) -> str:
    if not value:
        return ""
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return ""
    if parsed is None:
        return ""
    if parsed.tzinfo is None:
        return parsed.isoformat(timespec="seconds")
    return parsed.isoformat(timespec="seconds")


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in payload.get("headers") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip().lower()
        if name and name not in headers:
            headers[name] = str(item.get("value") or "")
    return headers


def _parts(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    if not isinstance(payload, dict):
        return
    yield payload
    for child in payload.get("parts") or []:
        if isinstance(child, dict):
            yield from _parts(child)


def _extract_body(payload: dict[str, Any]) -> tuple[str, bool]:
    """Prefer text/plain, then convert text/html. Cap the size."""
    plain: list[str] = []
    html: list[str] = []
    for part in _parts(payload):
        mime = str(part.get("mimeType") or "").lower()
        data = (part.get("body") or {}).get("data") or ""
        if not data:
            continue
        text = decode_body_data(str(data))
        if not text.strip():
            continue
        if mime == "text/plain":
            plain.append(text)
        elif mime == "text/html":
            html.append(html_to_text(text))

    body = "\n\n".join(block.strip() for block in plain if block.strip())
    if not body:
        body = "\n\n".join(block for block in html if block)
    body = _BLANK_LINES.sub("\n\n", body).strip()

    if len(body) > MAX_BODY_CHARS:
        return body[:MAX_BODY_CHARS].rstrip() + "…", True
    return body, False


def parse_message(message: dict[str, Any]) -> EmailRecord:
    """Build an :class:`EmailRecord` from one Gmail API message."""
    if not isinstance(message, dict):
        raise ValueError("A Gmail message must be an object.")
    payload = message.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    headers = _headers(payload)
    sender_name, sender_email = parseaddr(headers.get("from", ""))
    sender = decode_header_value(sender_name) or sender_email or "(unknown sender)"
    body, truncated = _extract_body(payload)
    labels = [str(label) for label in message.get("labelIds") or []]
    return EmailRecord(
        id=str(message.get("id") or ""),
        thread_id=str(message.get("threadId") or ""),
        sender=sender,
        sender_email=sender_email,
        subject=decode_header_value(headers.get("subject", "")) or "(no subject)",
        received_at=_to_iso(headers.get("date", "")),
        snippet=str(message.get("snippet") or "").strip(),
        body=body,
        body_truncated=truncated,
        unread="UNREAD" in labels,
        labels=labels,
    )


# -- client -------------------------------------------------------------
class GmailClient:
    """Read-only Gmail access for the connected account."""

    def __init__(
        self,
        settings: Settings | None = None,
        auth: GoogleAuth | None = None,
        service: Any | None = None,
    ) -> None:
        from app.core.config import get_settings

        self.settings = settings or get_settings()
        self.auth = auth
        self._service = service

    # -- availability ---------------------------------------------------
    def available(self) -> tuple[bool, str]:
        if self._service is not None:
            return True, ""
        if self.auth is None:
            return False, "Google authorization is not configured."
        status = self.auth.status("gmail")
        if not status["configured"]:
            return False, status["reason"]
        if not status["connected"]:
            return False, "Gmail is not connected. Use the Connect Google account button."
        return True, ""

    def _api(self) -> Any:
        if self._service is not None:
            return self._service
        if self.auth is None:
            raise ConfigError("Google authorization is not configured.")
        credentials = self.auth.credentials("gmail")
        try:
            from googleapiclient.discovery import build

            self._service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        except Exception as exc:  # discovery or credential problem
            logger.warning("Gmail client could not start (%s)", type(exc).__name__)
            raise ToolError("Maya could not open the Gmail client. Try again.") from exc
        return self._service

    # -- reads ----------------------------------------------------------
    def latest(self, limit: int = DEFAULT_LIMIT) -> list[EmailRecord]:
        return self._list("", limit)

    def search(self, query: str, limit: int = DEFAULT_LIMIT) -> list[EmailRecord]:
        return self._list(self._clean_query(query), limit)

    def get(self, message_id: str) -> EmailRecord:
        identifier = (message_id or "").strip()
        if not _MESSAGE_ID.match(identifier):
            raise ToolError("That email id is not valid.", status_code=400)
        message = self._execute(
            self._api().users().messages().get(userId="me", id=identifier, format="full")
        )
        if not isinstance(message, dict):
            raise ToolError("Gmail returned unreadable data for that email.")
        return parse_message(message)

    def profile(self) -> dict[str, str]:
        data = self._execute(self._api().users().getProfile(userId="me"))
        return {
            "email": str(data.get("emailAddress") or ""),
            "messages_total": str(data.get("messagesTotal") or ""),
        }

    # -- internals ------------------------------------------------------
    def _list(self, query: str, limit: int) -> list[EmailRecord]:
        count = max(1, min(int(limit or DEFAULT_LIMIT), MAX_RESULTS))
        kwargs: dict[str, Any] = {"userId": "me", "maxResults": count}
        if query:
            kwargs["q"] = query
        listing = self._execute(self._api().users().messages().list(**kwargs))
        if not isinstance(listing, dict):
            raise ToolError("Gmail returned unreadable data.")
        ids = [
            str(item.get("id"))
            for item in listing.get("messages") or []
            if isinstance(item, dict) and item.get("id")
        ][:count]

        records: list[EmailRecord] = []
        for identifier in ids:
            try:
                message = self._execute(
                    self._api().users().messages().get(userId="me", id=identifier, format="full")
                )
                if not isinstance(message, dict):
                    raise ValueError("message is not an object")
                records.append(parse_message(message))
            except GoogleAuthError:
                # An expired or revoked token must reach the user, not be skipped.
                raise
            except Exception as exc:  # one broken email must not hide the others
                logger.warning(
                    "Gmail message %s could not be read (%s)", identifier, type(exc).__name__
                )
        return [record for record in records if record.id]

    @staticmethod
    def _clean_query(query: str) -> str:
        text = " ".join((query or "").split())
        return text[:500]

    @staticmethod
    def _execute(request: Any) -> dict[str, Any]:
        """Run one Google API request and map failures to clear errors."""
        try:
            result = request.execute()
        except Exception as exc:
            status = _http_status(exc)
            if status is None:
                logger.warning("Gmail request failed (%s)", type(exc).__name__)
                raise ToolError(
                    "Gmail is not reachable from this machine. Check the network and try again."
                ) from exc
            if status == 401:
                raise GoogleAuthError(
                    "Gmail access expired or was revoked. Connect the account again.",
                    status_code=401,
                ) from exc
            if status == 404:
                raise ToolError(
                    "That email was not found in the connected account.", status_code=404
                ) from exc
            if status == 429 or (status == 403 and "ratelimit" in str(exc).lower().replace(" ", "")):
                raise ToolError(
                    "Gmail rate limit was reached. Try again in a minute.", status_code=429
                ) from exc
            if status == 403:
                raise ToolError(
                    "Gmail refused the request. Check that the Gmail API is enabled and that "
                    "read-only access was granted.",
                    status_code=403,
                ) from exc
            if status >= 500:
                raise ToolError("Gmail is unavailable right now. Try again later.") from exc
            raise ToolError(f"Gmail returned HTTP {status}.") from exc
        return result


def _http_status(exc: Exception) -> int | None:
    """Read an HTTP status from a Google API error without importing it eagerly."""
    response = getattr(exc, "resp", None)
    status = getattr(response, "status", None)
    if isinstance(status, int):
        return status
    if isinstance(status, str) and status.isdigit():
        return int(status)
    return None
