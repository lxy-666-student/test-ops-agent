"""故障案例的持久化与向量检索（V5.2：sqlite-vec 嵌入式）。

与 pgvector 版的区别：
- 不需要 Docker/PostgreSQL，数据库就是 `artifacts/cases.db` 一个文件；
- 向量表用 sqlite-vec 的 `vec0` 虚拟表，余弦距离查询；
- 元数据与向量分两张表，通过 rowid 关联。

这样本地 exe 可以零外部依赖地使用 RAG。
"""
import sqlite3
from collections.abc import Sequence
from contextlib import contextmanager
from pathlib import Path

import sqlite_vec
from loguru import logger

from ..config import PROJECT_ROOT, get_settings
from .schemas import FailureCaseCreate, FailureCaseHit


class CaseStore:
    """故障案例的持久化 + 向量检索（嵌入式 SQLite）。"""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._settings = get_settings()
        self._dim = self._settings.embedding_dimensions
        path = Path(db_path or self._settings.cases_db_path)
        self.db_path = path if path.is_absolute() else PROJECT_ROOT / path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("案例库: {}", self.db_path)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        try:
            yield conn
        finally:
            conn.close()

    # ---- 资源管理（每次操作短连接，close 保持接口兼容）----
    def close(self) -> None:
        pass

    def __enter__(self) -> "CaseStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---- 内部工具 ----
    def _validate_dimension(self, vector: Sequence[float]) -> None:
        if len(vector) != self._dim:
            raise ValueError(f"向量维度 {len(vector)} 与表定义 {self._dim} 不一致")

    # ---- 表结构 ----
    def init_schema(self) -> None:
        """幂等建表；如果已有表的维度和当前配置不一致，直接报错。"""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS failure_cases (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    error_signature TEXT NOT NULL,
                    category        TEXT NOT NULL,
                    root_cause      TEXT NOT NULL,
                    solution        TEXT NOT NULL,
                    outcome         TEXT NOT NULL,
                    source          TEXT NOT NULL,
                    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                f"""
                CREATE VIRTUAL TABLE IF NOT EXISTS vec_cases USING vec0(
                    embedding float[{self._dim}] distance_metric=cosine
                )
                """
            )
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'vec_cases'"
            ).fetchone()
            if row and f"float[{self._dim}]" not in row["sql"]:
                raise ValueError(
                    f"案例库维度与配置不一致（期望 {self._dim}）；"
                    "请删除 artifacts/cases.db 后重建"
                )
            conn.commit()
        logger.info("案例库表结构初始化完成（sqlite-vec）")

    # ---- 写 ----
    def _insert_row(self, conn, case: FailureCaseCreate, embedding: Sequence[float]) -> int:
        cur = conn.execute(
            """
            INSERT INTO failure_cases
                (error_signature, category, root_cause, solution, outcome, source)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                case.error_signature,
                case.category,
                case.root_cause,
                case.solution,
                case.outcome,
                case.source,
            ),
        )
        new_id = cur.lastrowid
        conn.execute(
            "INSERT INTO vec_cases(rowid, embedding) VALUES (?, ?)",
            (new_id, sqlite_vec.serialize_float32([float(x) for x in embedding])),
        )
        return new_id

    def insert_case(self, case: FailureCaseCreate, embedding: Sequence[float]) -> int:
        """插入一条案例，返回自增 id。"""
        self._validate_dimension(embedding)
        with self._connect() as conn:
            try:
                new_id = self._insert_row(conn, case, embedding)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        logger.info("案例已入库: id={} category={}", new_id, case.category)
        return new_id

    def insert_batch(
        self, cases: list[FailureCaseCreate], embeddings: list[list[float]]
    ) -> dict[str, int]:
        """批量插入（单事务：要么全成功，要么全回滚）。"""
        if len(cases) != len(embeddings):
            raise ValueError(f"案例数 {len(cases)} 与向量数 {len(embeddings)} 不一致")
        results: dict[str, int] = {}
        with self._connect() as conn:
            try:
                for case, embedding in zip(cases, embeddings):
                    self._validate_dimension(embedding)
                    results[case.error_signature] = self._insert_row(conn, case, embedding)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        logger.info("批量入库成功: {} 条", len(results))
        return results

    # ---- 读 ----
    def search_similar(
        self,
        embedding: Sequence[float],
        top_k: int = 3,
        only_successful: bool = True,
    ) -> list[FailureCaseHit]:
        """余弦距离 top-k；only_successful=True 时只召回成功案例。"""
        self._validate_dimension(embedding)
        query = sqlite_vec.serialize_float32([float(x) for x in embedding])
        sql = """
            SELECT f.id, f.error_signature, f.category, f.root_cause,
                   f.solution, f.outcome, f.source,
                   1 - v.distance AS similarity
            FROM vec_cases v
            JOIN failure_cases f ON f.id = v.rowid
            WHERE v.embedding MATCH ? AND k = ?
        """
        params: list = [query, top_k]
        if only_successful:
            sql += " AND f.outcome = 'success'"
        sql += " ORDER BY v.distance"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        results = []
        for row in rows:
            data = dict(row)
            data["similarity"] = max(-1.0, min(1.0, data["similarity"]))
            results.append(FailureCaseHit(**data))
        return results

    def count(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT count(*) AS n FROM failure_cases").fetchone()["n"]

    def existing_signatures(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT error_signature FROM failure_cases").fetchall()
        return {self.normalize_signature(row["error_signature"]) for row in rows}

    @staticmethod
    def normalize_signature(error_signature: str) -> str:
        """归一化：去首尾空白 + 合并连续空白 + 转小写。"""
        return " ".join(error_signature.split()).lower()
