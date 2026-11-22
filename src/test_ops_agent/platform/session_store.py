"""会话持久化：SQLite（单文件、事务、可查询）。

为什么不用 JSON 文件：
- 多窗口并发写会互相覆盖；
- 列表/查询要全量读文件；
- SQLite 单文件、事务、WAL，足够单机使用。
"""
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .repair_models import AgentRound
from .session_models import Session, SessionContext, SessionSummary

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id                TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    summary           TEXT NOT NULL DEFAULT '',
    context_json      TEXT NOT NULL,
    max_context_chars INTEGER NOT NULL DEFAULT 8000
);

CREATE TABLE IF NOT EXISTS rounds (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL,
    round_id     TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);

CREATE INDEX IF NOT EXISTS idx_rounds_session ON rounds(session_id, id);
"""


class SessionStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- 会话 ----
    def create(
        self,
        title: str,
        context: SessionContext | None = None,
        max_context_chars: int = 8000,
    ) -> Session:
        now = datetime.now()
        session = Session(
            id=f"sess_{uuid.uuid4().hex[:12]}",
            title=title,
            created_at=now,
            updated_at=now,
            context=context or SessionContext(),
            max_context_chars=max_context_chars,
        )
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at, summary, context_json, max_context_chars)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    session.id,
                    session.title,
                    now.isoformat(),
                    now.isoformat(),
                    "",
                    session.context.model_dump_json(),
                    session.max_context_chars,
                ),
            )
        return session

    def get(self, session_id: str) -> Session:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row is None:
                raise KeyError(f"会话不存在: {session_id}")
            rounds = [
                AgentRound.model_validate_json(item["payload_json"])
                for item in conn.execute(
                    "SELECT payload_json FROM rounds WHERE session_id = ? ORDER BY id",
                    (session_id,),
                ).fetchall()
            ]
        return Session(
            id=row["id"],
            title=row["title"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            rounds=rounds,
            summary=row["summary"],
            context=SessionContext.model_validate_json(row["context_json"]),
            max_context_chars=row["max_context_chars"],
        )

    def list(self, limit: int = 50) -> list[SessionSummary]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT s.*, (SELECT count(*) FROM rounds r WHERE r.session_id = s.id) AS round_count
                FROM sessions s
                ORDER BY s.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            SessionSummary(
                id=row["id"],
                title=row["title"],
                created_at=datetime.fromisoformat(row["created_at"]),
                updated_at=datetime.fromisoformat(row["updated_at"]),
                round_count=row["round_count"],
                project_root=SessionContext.model_validate_json(row["context_json"]).project_root,
            )
            for row in rows
        ]

    # ---- 轮次 ----
    def append_round(self, session_id: str, round_: AgentRound) -> None:
        now = datetime.now().isoformat()
        with self._conn() as conn:
            exists = conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if exists is None:
                raise KeyError(f"会话不存在: {session_id}")
            conn.execute(
                "INSERT INTO rounds (session_id, round_id, created_at, payload_json) VALUES (?, ?, ?, ?)",
                (session_id, round_.round_id, now, round_.model_dump_json()),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
            )

    def update_summary(self, session_id: str, summary: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE sessions SET summary = ?, updated_at = ? WHERE id = ?",
                (summary, datetime.now().isoformat(), session_id),
            )

    def update_context(self, session_id: str, context: SessionContext) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE sessions SET context_json = ?, updated_at = ? WHERE id = ?",
                (context.model_dump_json(), datetime.now().isoformat(), session_id),
            )

    def delete(self, session_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM rounds WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
