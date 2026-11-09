"""故障案例的持久化与向量检索（V4.0）。

设计要点（面试可讲）：
- 用 psycopg3 的 dict_row：查询结果直接是 dict，少一层手写字段映射；
- 向量以文本 '[a,b,c]' 传入，SQL 里 `%s::vector` 转型 —— 不依赖 pgvector-python 封装，
  这样才能讲清"向量在库里怎么存、距离怎么算"；
- pgvector 的 `<=>` 是余弦**距离**（= 1 - 余弦相似度）：
  ORDER BY 距离升序，等价于相似度降序。
"""
from collections.abc import Sequence

import psycopg
from loguru import logger
from psycopg.rows import dict_row

from ..config import get_settings
from .schemas import FailureCaseCreate, FailureCaseHit

# 拆成多条语句执行：CREATE EXTENSION 必须先成功，后面的表/索引才能引用 vector 类型
_SCHEMA_STATEMENTS = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    """
    CREATE TABLE IF NOT EXISTS failure_cases (
        id              BIGSERIAL PRIMARY KEY,
        error_signature TEXT NOT NULL,
        category        TEXT NOT NULL,
        root_cause      TEXT NOT NULL,
        solution        TEXT NOT NULL,
        outcome         TEXT NOT NULL,
        source          TEXT NOT NULL,
        embedding       vector(1024),
        created_at      TIMESTAMPTZ DEFAULT now()
    )
    """,
    # HNSW 近似最近邻索引：数据量上来后避免全表扫描（pgvector >= 0.5）
    """
    CREATE INDEX IF NOT EXISTS idx_failure_cases_embedding
        ON failure_cases USING hnsw (embedding vector_cosine_ops)
    """,
]


class CaseStore:
    """故障案例的持久化 + 向量检索。"""

    def __init__(self, dsn: str | None = None) -> None:
        self._settings = get_settings()
        self._dim = self._settings.embedding_dimensions
        self._dsn = dsn or self._settings.pgvector_dsn
        logger.info("正在连接 pgvector ...")
        self._conn = psycopg.connect(self._dsn, row_factory=dict_row)
        # 连通性自检：配置错了在构造时就暴露，而不是第一次查询时才炸
        self._conn.execute("SELECT 1").fetchone()
        logger.info("pgvector 连接成功")

    # ---- 资源管理：with 语句自动关闭连接 ----
    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "CaseStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---- 内部工具 ----
    @staticmethod
    def _to_vector_literal(vector: Sequence[float]) -> str:
        """列表 → pgvector 接受的 '[a,b,c]' 文本格式。"""
        return "[" + ",".join(str(float(x)) for x in vector) + "]"

    def _validate_dimension(self, vector: Sequence[float]) -> None:
        if len(vector) != self._dim:
            # 维度锁死：表定义 vector(1024)，传 1536 维必然失败，提前给出可读错误
            raise ValueError(f"向量维度 {len(vector)} 与表定义 {self._dim} 不一致")

    # ---- 表结构 ----
    def init_schema(self) -> None:
        """幂等建表 + 建索引。"""
        with self._conn.cursor() as cur:
            for statement in _SCHEMA_STATEMENTS:
                cur.execute(statement)
        self._conn.commit()
        logger.info("数据库表结构初始化完成")

    # ---- 写 ----
    def _insert_row(self, case: FailureCaseCreate, embedding: Sequence[float]) -> int:
        """插入一行但**不提交事务**，由调用方决定 commit / rollback。"""
        sql = """
            INSERT INTO failure_cases
                (error_signature, category, root_cause, solution, outcome, source, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
            RETURNING id
        """
        with self._conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    case.error_signature,
                    case.category,
                    case.root_cause,
                    case.solution,
                    case.outcome,
                    case.source,
                    self._to_vector_literal(embedding),
                ),
            )
            return cur.fetchone()["id"]

    def insert_case(self, case: FailureCaseCreate, embedding: Sequence[float]) -> int:
        """插入一条案例，返回自增 id。"""
        self._validate_dimension(embedding)
        try:
            new_id = self._insert_row(case, embedding)
            self._conn.commit()
        except Exception:
            self._conn.rollback()  # 失败必须回滚，否则连接会卡在异常事务里
            raise
        logger.info("案例已入库: id={} category={}", new_id, case.category)
        return new_id

    def insert_batch(
        self, cases: list[FailureCaseCreate], embeddings: list[list[float]]
    ) -> dict[str, int]:
        """批量插入（单事务：要么全成功，要么全回滚），返回 {error_signature: id}。"""
        if len(cases) != len(embeddings):
            raise ValueError(f"案例数 {len(cases)} 与向量数 {len(embeddings)} 不一致")
        results: dict[str, int] = {}
        try:
            for case, embedding in zip(cases, embeddings):
                self._validate_dimension(embedding)
                results[case.error_signature] = self._insert_row(case, embedding)
            self._conn.commit()
        except Exception:
            self._conn.rollback()  # 整批回滚：避免出现"一半入库、一半丢失"的脏状态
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
        """向量检索 top-k。

        only_successful=True 时只召回执行成功的案例 ——
        失败案例可以留档分析，但不该作为"解决方案"推荐给新故障。
        """
        self._validate_dimension(embedding)
        literal = self._to_vector_literal(embedding)
        where_clause = "WHERE outcome = 'success'" if only_successful else ""
        sql = f"""
            SELECT id, error_signature, category, root_cause, solution,
                   outcome, source,
                   1 - (embedding <=> %s::vector) AS similarity
            FROM failure_cases
            {where_clause}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """
        with self._conn.cursor() as cur:
            cur.execute(sql, (literal, literal, top_k))
            rows = cur.fetchall()
        return [FailureCaseHit(**row) for row in rows]

    def count(self) -> int:
        """案例总数（演示脚本与健康检查用）。"""
        with self._conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM failure_cases")
            return cur.fetchone()["n"]

    def existing_signatures(self) -> set[str]:
        """返回库里已有案例的归一化 error_signature 集合（去重用）。"""
        # TODO-1: SELECT error_signature FROM failure_cases
        # 返回 {self._normalize(row["error_signature"]) for row in rows}
        with self._conn.cursor() as cur:
            cur.execute("SELECT error_signature FROM failure_cases")
            rows = cur.fetchall()

        return {self.normalize_signature(row["error_signature"]) for row in rows}

    @staticmethod
    def normalize_signature(error_signature: str) -> str:
        """归一化：去首尾空白 + 合并连续空白（含制表符/换行）+ 转小写。

        公开方法：ingest 模块也要用它做比对，跨模块不该调私有方法。
        """
        return " ".join(error_signature.split()).lower()