"""
SQLite-backed session store.
Python equivalent of SessionStore.cs in the C# thin-api.

Each session holds:
  - conversation_history : the full message list passed to chat_async()
  - pending_tool / pending_args : a write-tool call waiting for guest confirmation
  - last_summary : the confirmation message shown to the guest before the gate
  - day / messages_today : rolling daily message counter
  - bookings / cancellations : per-session write counters
"""

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


@dataclass
class Session:
    client: str
    session_id: str
    conversation_history: list = field(default_factory=list)
    pending_tool: Optional[str] = None   # write tool waiting for approval
    pending_args: Optional[str] = None   # JSON string of args to pass on confirm
    last_summary: Optional[str] = None   # confirmation text shown to the guest
    day: str = ""
    messages_today: int = 0
    bookings: int = 0
    cancellations: int = 0
    is_new: bool = False


class SessionStore:
    """
    Maps (client, session_id) to a Session row in SQLite.

    Uses a single persistent connection with check_same_thread=False so it
    works from asyncio tasks. Swap for a connection pool if you run multiple
    worker processes.
    """

    MAX_HISTORY = 20  # keep only the latest N turns to bound row size

    def __init__(self, db_path: str = "vbutler_sessions.db"):
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _init(self):
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                client          TEXT    NOT NULL,
                session_id      TEXT    NOT NULL,
                conversation    TEXT,
                pending_tool    TEXT,
                pending_args    TEXT,
                last_summary    TEXT,
                day             TEXT    NOT NULL,
                messages_today  INTEGER NOT NULL,
                bookings        INTEGER NOT NULL,
                cancellations   INTEGER NOT NULL,
                updated_utc     TEXT    NOT NULL,
                PRIMARY KEY (client, session_id)
            )
        """)
        self._conn.commit()

    def load(self, client: str, session_id: str, today: str) -> Session:
        row = self._conn.execute(
            """SELECT conversation, pending_tool, pending_args, last_summary,
                      day, messages_today, bookings, cancellations
               FROM sessions WHERE client = ? AND session_id = ?""",
            (client, session_id),
        ).fetchone()

        if row is None:
            return Session(client=client, session_id=session_id, day=today, is_new=True)

        history: list = []
        if row["conversation"]:
            try:
                history = json.loads(row["conversation"])
            except (json.JSONDecodeError, TypeError):
                history = []

        s = Session(
            client=client,
            session_id=session_id,
            conversation_history=history,
            pending_tool=row["pending_tool"],
            pending_args=row["pending_args"],
            last_summary=row["last_summary"],
            day=row["day"],
            messages_today=row["messages_today"],
            bookings=row["bookings"],
            cancellations=row["cancellations"],
        )

        # Daily message counter resets at midnight; booking counters do not.
        if s.day != today:
            s.day = today
            s.messages_today = 0

        return s

    def save(self, s: Session):
        trimmed = s.conversation_history[-self.MAX_HISTORY:]
        history_json = json.dumps(trimmed, ensure_ascii=False)

        self._conn.execute(
            """INSERT INTO sessions
                   (client, session_id, conversation, pending_tool, pending_args,
                    last_summary, day, messages_today, bookings, cancellations, updated_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(client, session_id) DO UPDATE SET
                   conversation    = excluded.conversation,
                   pending_tool    = excluded.pending_tool,
                   pending_args    = excluded.pending_args,
                   last_summary    = excluded.last_summary,
                   day             = excluded.day,
                   messages_today  = excluded.messages_today,
                   bookings        = excluded.bookings,
                   cancellations   = excluded.cancellations,
                   updated_utc     = excluded.updated_utc""",
            (
                s.client, s.session_id, history_json,
                s.pending_tool, s.pending_args, s.last_summary,
                s.day, s.messages_today, s.bookings, s.cancellations,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        self._conn.commit()
