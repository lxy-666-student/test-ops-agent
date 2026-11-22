"""本地异步任务管理器（V5 本地版，替代 Celery/Redis）。

适用场景：
- 修复/测试是长任务，HTTP 请求不能一直阻塞；
- 单机 exe，不需要 broker；用线程池 + SQLite 状态即可。

注意：默认单 worker，串行执行，避免多个修复同时操作同一个容器。
"""
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable

from fastapi.encoders import jsonable_encoder
from loguru import logger

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    status      TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    result_json TEXT,
    error       TEXT
);
"""


class TaskManager:
    def __init__(self, db_path: Path, max_workers: int = 1) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="task")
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

    def _update(self, task_id: str, status: str, result_json: str | None = None, error: str | None = None) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE tasks SET status=?, updated_at=?, result_json=?, error=? WHERE id=?",
                (status, datetime.now().isoformat(), result_json, error, task_id),
            )

    def submit(self, kind: str, fn: Callable[[], object]) -> str:
        task_id = f"task_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO tasks (id, kind, status, created_at, updated_at) VALUES (?, ?, 'pending', ?, ?)",
                (task_id, kind, now, now),
            )
        self._executor.submit(self._run, task_id, fn)
        return task_id

    def _run(self, task_id: str, fn: Callable[[], object]) -> None:
        import json

        self._update(task_id, "running")
        try:
            result = fn()
            self._update(
                task_id,
                "succeeded",
                result_json=json.dumps(jsonable_encoder(result), ensure_ascii=False),
            )
        except Exception as exc:  # noqa: BLE001 —— 任务失败要记录，而不是吞掉
            logger.exception("任务 {} 失败", task_id)
            self._update(task_id, "failed", error=f"{type(exc).__name__}: {exc}")

    def get(self, task_id: str) -> dict:
        import json

        with self._conn() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(f"任务不存在: {task_id}")
        return {
            "task_id": row["id"],
            "kind": row["kind"],
            "status": row["status"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": row["error"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def close(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
