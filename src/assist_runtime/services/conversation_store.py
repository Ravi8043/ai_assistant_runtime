"""Persistent conversation history, intentionally separate from graph checkpoints."""

from __future__ import annotations

import json
import sqlite3
import builtins
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field

from assist_runtime.config.settings import RuntimeSettings, ensure_private_directory, secure_local_file


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Conversation(BaseModel):
    id: str
    title: str
    summary: str = ""
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationMessage(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConversationStore(Protocol):
    def create(self, title: str = "New conversation") -> Conversation: ...
    def get(self, conversation_id: str) -> Conversation | None: ...
    def list(self, limit: int = 50) -> list[Conversation]: ...
    def messages(self, conversation_id: str, limit: int | None = None) -> builtins.list[ConversationMessage]: ...
    def append(self, conversation_id: str, role: str, content: str, metadata: dict[str, Any] | None = None) -> ConversationMessage: ...
    def update_summary(self, conversation_id: str, summary: str) -> None: ...
    def delete(self, conversation_id: str) -> bool: ...


class SQLiteConversationStore:
    """SQLite-backed local conversation repository with versioned schema."""

    def __init__(self, path: str | Path | None = None) -> None:
        if path is None:
            path = RuntimeSettings.from_environment().conversation_db
        self.path = Path(path).expanduser().resolve()
        ensure_private_directory(self.path.parent)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def initialize(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                db.executescript(
                    """
                    CREATE TABLE conversations (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        summary TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE messages (
                        id TEXT PRIMARY KEY,
                        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                        role TEXT NOT NULL CHECK(role IN ('user','assistant','system','tool')),
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        metadata_json TEXT NOT NULL DEFAULT '{}'
                    );
                    CREATE INDEX messages_conversation_time ON messages(conversation_id, created_at, id);
                    PRAGMA user_version=1;
                    """
                )
                version = 1
            if version < 2:
                db.executescript(
                    """
                    CREATE TABLE executions (
                        id TEXT PRIMARY KEY,
                        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                        user_input TEXT NOT NULL,
                        status TEXT NOT NULL CHECK(status IN ('running','interrupted','completed','failed')),
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX executions_conversation_status ON executions(conversation_id,status,created_at);
                    PRAGMA user_version=2;
                    """
                )
        secure_local_file(self.path)

    @staticmethod
    def _row_to_conversation(row: sqlite3.Row) -> Conversation:
        return Conversation(
            id=row["id"], title=row["title"], summary=row["summary"],
            created_at=row["created_at"], updated_at=row["updated_at"],
            message_count=row["message_count"],
        )

    def create(self, title: str = "New conversation") -> Conversation:
        now = _utc_now()
        conversation_id = str(uuid4())
        with self._connect() as db:
            db.execute(
                "INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)",
                (conversation_id, title[:160] or "New conversation", now, now),
            )
        return self.get(conversation_id)  # type: ignore[return-value]

    def get(self, conversation_id: str) -> Conversation | None:
        with self._connect() as db:
            row = db.execute(
                """SELECT c.*, COUNT(m.id) AS message_count FROM conversations c
                   LEFT JOIN messages m ON m.conversation_id=c.id
                   WHERE c.id=? GROUP BY c.id""",
                (conversation_id,),
            ).fetchone()
        return self._row_to_conversation(row) if row else None

    def list(self, limit: int = 50) -> list[Conversation]:
        limit = max(1, min(int(limit), 500))
        with self._connect() as db:
            rows = db.execute(
                """SELECT c.*, COUNT(m.id) AS message_count FROM conversations c
                   LEFT JOIN messages m ON m.conversation_id=c.id
                   GROUP BY c.id ORDER BY c.updated_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [self._row_to_conversation(row) for row in rows]

    def messages(self, conversation_id: str, limit: int | None = None) -> builtins.list[ConversationMessage]:
        with self._connect() as db:
            if limit is None:
                rows = db.execute(
                    "SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at,id",
                    (conversation_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT * FROM (SELECT * FROM messages WHERE conversation_id=?
                       ORDER BY created_at DESC,id DESC LIMIT ?) ORDER BY created_at,id""",
                    (conversation_id, max(1, int(limit))),
                ).fetchall()
        return [
            ConversationMessage(
                id=row["id"], conversation_id=row["conversation_id"], role=row["role"],
                content=row["content"], created_at=row["created_at"],
                metadata=json.loads(row["metadata_json"]),
            ) for row in rows
        ]

    def append(
        self, conversation_id: str, role: str, content: str,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage:
        if role not in {"user", "assistant", "system", "tool"}:
            raise ValueError(f"Unsupported conversation role: {role}")
        if self.get(conversation_id) is None:
            raise KeyError(f"Conversation not found: {conversation_id}")
        message = ConversationMessage(
            id=str(uuid4()), conversation_id=conversation_id, role=role,
            content=content, created_at=datetime.now(timezone.utc), metadata=metadata or {},
        )
        with self._connect() as db:
            db.execute(
                "INSERT INTO messages(id,conversation_id,role,content,created_at,metadata_json) VALUES(?,?,?,?,?,?)",
                (message.id, conversation_id, role, content, message.created_at.isoformat(),
                 json.dumps(message.metadata, default=str)),
            )
            db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (_utc_now(), conversation_id))
            first_user = db.execute(
                "SELECT content FROM messages WHERE conversation_id=? AND role='user' ORDER BY created_at,id LIMIT 1",
                (conversation_id,),
            ).fetchone()
            if first_user:
                title = " ".join(first_user[0].split())[:80] or "New conversation"
                db.execute("UPDATE conversations SET title=? WHERE id=? AND title='New conversation'", (title, conversation_id))
        return message

    def update_summary(self, conversation_id: str, summary: str) -> None:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE conversations SET summary=?,updated_at=? WHERE id=?",
                (summary, _utc_now(), conversation_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Conversation not found: {conversation_id}")

    def delete(self, conversation_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
            return cursor.rowcount > 0

    def start_execution(self, conversation_id: str, user_input: str, execution_id: str | None = None) -> str:
        execution_id = execution_id or str(uuid4())
        now = _utc_now()
        with self._connect() as db:
            db.execute(
                "INSERT INTO executions(id,conversation_id,user_input,status,created_at,updated_at) VALUES(?,?,?,'running',?,?)",
                (execution_id, conversation_id, user_input, now, now),
            )
        return execution_id

    def update_execution(self, execution_id: str, status: str) -> None:
        if status not in {"running", "interrupted", "completed", "failed"}:
            raise ValueError(f"Unsupported execution status: {status}")
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE executions SET status=?,updated_at=? WHERE id=?",
                (status, _utc_now(), execution_id),
            )
            if not cursor.rowcount:
                raise KeyError(f"Execution not found: {execution_id}")

    def executions(self, conversation_id: str, pending_only: bool = False) -> builtins.list[dict[str, Any]]:
        with self._connect() as db:
            query = "SELECT * FROM executions WHERE conversation_id=?"
            params: tuple[Any, ...] = (conversation_id,)
            if pending_only:
                query += " AND status IN ('running','interrupted')"
            query += " ORDER BY created_at,id"
            rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]
