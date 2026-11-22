"""测试运行上下文持久化：run_id → 完整用例 + 环境 + 结果。

为什么需要：
- 修复请求只带 run_id + case_ids（避免传输 token/headers）；
- 服务重启后仍能根据 run_id 找回完整用例并重跑验证。
"""
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .model import TestCase
from .result import RunResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    cases_json  TEXT NOT NULL,
    env_json    TEXT NOT NULL,
    result_json TEXT NOT NULL
);
"""


class RunStore:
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

    def save(self, cases: list[TestCase], env: dict[str, str], result: RunResult) -> str:
        import json

        run_id = f"run_{uuid.uuid4().hex[:10]}"
        cases_json = json.dumps(
            [case.model_dump(mode="json") for case in cases], ensure_ascii=False
        )
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO runs (id, created_at, cases_json, env_json, result_json)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    run_id,
                    datetime.now().isoformat(),
                    cases_json,
                    json.dumps(env, ensure_ascii=False),
                    result.model_dump_json(),
                ),
            )
        return run_id

    def get(self, run_id: str) -> tuple[list[TestCase], dict[str, str], RunResult]:
        import json

        with self._conn() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"运行记录不存在: {run_id}")
        cases = [TestCase.model_validate(item) for item in json.loads(row["cases_json"])]
        return cases, json.loads(row["env_json"]), RunResult.model_validate_json(row["result_json"])
