"""SQLite storage.

One database file holds conversations, messages, document metadata and interview
sessions. Connections are short-lived, so the app works with the default test
client without thread-sharing problems.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    pages INTEGER NOT NULL DEFAULT 0,
    chunks INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS interviews (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'intermediate',
    status TEXT NOT NULL DEFAULT 'active',
    turns TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_interviews_conversation ON interviews(conversation_id, status);

CREATE TABLE IF NOT EXISTS pending_events (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL DEFAULT '',
    draft TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    event_id TEXT NOT NULL DEFAULT '',
    event_link TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pending_events_conversation ON pending_events(conversation_id, status);
CREATE INDEX IF NOT EXISTS idx_pending_events_fingerprint ON pending_events(fingerprint, status);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pending_row(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    try:
        record["draft"] = json.loads(record.get("draft") or "{}")
    except ValueError:
        record["draft"] = {}
    return record


class Database:
    """Thin, explicit data access layer. No ORM, one file, one lock."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            yield connection
            connection.commit()
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._lock, self.connect() as connection:
            connection.executescript(SCHEMA)

    # -- conversations --------------------------------------------------
    def create_conversation(self, title: str = "") -> dict[str, Any]:
        conversation_id = uuid.uuid4().hex
        stamp = now_iso()
        with self._lock, self.connect() as connection:
            connection.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (conversation_id, title.strip()[:120], stamp, stamp),
            )
        return {
            "id": conversation_id,
            "title": title.strip()[:120],
            "created_at": stamp,
            "updated_at": stamp,
        }

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def touch_conversation(self, conversation_id: str, title: str | None = None) -> None:
        with self._lock, self.connect() as connection:
            if title:
                connection.execute(
                    "UPDATE conversations SET updated_at = ?, title = ? WHERE id = ?",
                    (now_iso(), title.strip()[:120], conversation_id),
                )
            else:
                connection.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now_iso(), conversation_id),
                )

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._lock, self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )
            connection.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            connection.execute("DELETE FROM interviews WHERE conversation_id = ?", (conversation_id,))
            connection.execute("DELETE FROM pending_events WHERE conversation_id = ?", (conversation_id,))
        return cursor.rowcount > 0

    # -- messages -------------------------------------------------------
    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        agent: str = "",
    ) -> None:
        with self._lock, self.connect() as connection:
            connection.execute(
                "INSERT INTO messages (conversation_id, role, content, agent, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (conversation_id, role, content, agent, now_iso()),
            )

    def get_messages(self, conversation_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM (SELECT * FROM messages WHERE conversation_id = ?"
                " ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                (conversation_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    # -- documents ------------------------------------------------------
    def save_document(
        self,
        *,
        document_id: str,
        filename: str,
        pages: int,
        chunks: int,
        size_bytes: int,
    ) -> dict[str, Any]:
        record = {
            "id": document_id,
            "filename": filename,
            "pages": pages,
            "chunks": chunks,
            "size_bytes": size_bytes,
            "created_at": now_iso(),
        }
        with self._lock, self.connect() as connection:
            connection.execute(
                "INSERT INTO documents (id, filename, pages, chunks, size_bytes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    record["id"],
                    record["filename"],
                    record["pages"],
                    record["chunks"],
                    record["size_bytes"],
                    record["created_at"],
                ),
            )
        return record

    def list_documents(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM documents ORDER BY created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_document(self, document_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        return dict(row) if row else None

    def latest_document(self) -> dict[str, Any] | None:
        documents = self.list_documents()
        return documents[0] if documents else None

    def delete_document(self, document_id: str) -> bool:
        with self._lock, self.connect() as connection:
            cursor = connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        return cursor.rowcount > 0

    # -- interviews -----------------------------------------------------
    def create_interview(
        self, conversation_id: str, topic: str, level: str = "intermediate"
    ) -> dict[str, Any]:
        interview_id = uuid.uuid4().hex
        stamp = now_iso()
        with self._lock, self.connect() as connection:
            connection.execute(
                "INSERT INTO interviews (id, conversation_id, topic, level, status, turns,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, 'active', '[]', ?, ?)",
                (interview_id, conversation_id, topic[:120], level[:20], stamp, stamp),
            )
        return {
            "id": interview_id,
            "conversation_id": conversation_id,
            "topic": topic[:120],
            "level": level[:20],
            "status": "active",
            "turns": [],
            "created_at": stamp,
            "updated_at": stamp,
        }

    def get_active_interview(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM interviews WHERE conversation_id = ? AND status = 'active'"
                " ORDER BY updated_at DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()
        if not row:
            return None
        record = dict(row)
        try:
            record["turns"] = json.loads(record.get("turns") or "[]")
        except ValueError:
            record["turns"] = []
        return record

    def update_interview(
        self,
        interview_id: str,
        *,
        turns: list[dict[str, Any]],
        status: str = "active",
    ) -> None:
        with self._lock, self.connect() as connection:
            connection.execute(
                "UPDATE interviews SET turns = ?, status = ?, updated_at = ? WHERE id = ?",
                (json.dumps(turns), status, now_iso(), interview_id),
            )

    # -- pending calendar events ----------------------------------------
    def create_pending_event(
        self,
        *,
        conversation_id: str,
        draft: dict[str, Any],
        fingerprint: str,
        created_at: str = "",
    ) -> dict[str, Any]:
        """Save a draft that waits for an explicit confirmation."""
        pending_id = uuid.uuid4().hex
        stamp = created_at or now_iso()
        with self._lock, self.connect() as connection:
            connection.execute(
                "INSERT INTO pending_events (id, conversation_id, draft, fingerprint, status,"
                " event_id, event_link, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, 'pending', '', '', ?, ?)",
                (pending_id, conversation_id, json.dumps(draft), fingerprint, stamp, stamp),
            )
        return {
            "id": pending_id,
            "conversation_id": conversation_id,
            "draft": draft,
            "fingerprint": fingerprint,
            "status": "pending",
            "event_id": "",
            "event_link": "",
            "created_at": stamp,
        }

    def get_pending_event(self, pending_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM pending_events WHERE id = ?", (pending_id,)
            ).fetchone()
        return _pending_row(row) if row else None

    def open_pending_event(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM pending_events WHERE conversation_id = ? AND status = 'pending'"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()
        return _pending_row(row) if row else None

    def claim_pending_event(self, pending_id: str) -> dict[str, Any] | None:
        """Take a pending event for creation. Only one caller can win."""
        with self._lock, self.connect() as connection:
            cursor = connection.execute(
                "UPDATE pending_events SET status = 'creating', updated_at = ?"
                " WHERE id = ? AND status = 'pending'",
                (now_iso(), pending_id),
            )
            if cursor.rowcount != 1:
                return None
            row = connection.execute(
                "SELECT * FROM pending_events WHERE id = ?", (pending_id,)
            ).fetchone()
        return _pending_row(row) if row else None

    def finish_pending_event(
        self,
        pending_id: str,
        *,
        status: str,
        event_id: str = "",
        event_link: str = "",
    ) -> None:
        with self._lock, self.connect() as connection:
            connection.execute(
                "UPDATE pending_events SET status = ?, event_id = ?, event_link = ?,"
                " updated_at = ? WHERE id = ?",
                (status, event_id, event_link, now_iso(), pending_id),
            )

    def release_pending_event(self, pending_id: str) -> None:
        """Put a claimed event back so the user can try again."""
        with self._lock, self.connect() as connection:
            connection.execute(
                "UPDATE pending_events SET status = 'pending', updated_at = ?"
                " WHERE id = ? AND status = 'creating'",
                (now_iso(), pending_id),
            )

    def find_created_event(self, fingerprint: str) -> dict[str, Any] | None:
        """The created event with the same details, if one exists."""
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM pending_events WHERE fingerprint = ? AND status = 'created'"
                " ORDER BY updated_at DESC LIMIT 1",
                (fingerprint,),
            ).fetchone()
        return _pending_row(row) if row else None
