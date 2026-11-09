"""案例入库管线（V4.0）：读文件 → 校验 → 去重 → 向量化 → 入库。

设计要点：
- 幂等：重复执行不会产生重复案例；
- 部分失败不中断：单个文件坏掉不影响其他文件，最后统一汇报；
- 先校验后向量化：脏数据不应浪费 Embedding 调用（每个 token 都是钱）。
"""
import json
from pathlib import Path

from loguru import logger
from pydantic import BaseModel, Field, ValidationError

from .embedding import EmbeddingClient
from .schemas import FailureCaseCreate
from .store import CaseStore


class IngestReport(BaseModel):
    """入库结果汇总。"""

    total_files: int = 0
    inserted: int = 0
    skipped_duplicates: int = 0
    failed: list[str] = Field(default_factory=list)  # 形如 "文件名: 原因"

    @property
    def ok(self) -> bool:
        return not self.failed


def load_cases(cases_dir: Path) -> tuple[list[FailureCaseCreate], list[str]]:
    """读取目录下所有 .json 案例并校验，返回 (合法案例, 错误描述)。

    单个文件失败只记录错误，不中断整批（批处理脚本的通用原则）。
    """
    valid_cases: list[FailureCaseCreate] = []
    errors: list[str] = []

    for file in sorted(cases_dir.glob("*.json")):
        try:
            with open(file, encoding="utf-8") as f:
                data = json.load(f)
            valid_cases.append(FailureCaseCreate.model_validate(data))
        except json.JSONDecodeError as exc:
            errors.append(f"{file.name}: JSON 解析失败 - {exc}")
        except ValidationError as exc:
            # 只报告第一个错误位置，避免一个文件刷出几十行日志
            first = exc.errors()[0]
            errors.append(f"{file.name}: 字段校验失败 - {first['loc']} {first['msg']}")
        except OSError as exc:
            errors.append(f"{file.name}: 读取失败 - {exc}")

    return valid_cases, errors


def ingest_cases(
    cases_dir: Path, store: CaseStore, embedder: EmbeddingClient
) -> IngestReport:
    """执行入库：加载 → 去重（含批内去重）→ 批量向量化 → 单事务批量插入。"""
    report = IngestReport()

    cases, errors = load_cases(cases_dir)
    report.failed.extend(errors)
    report.total_files = len(cases) + len(errors)

    # 去重：库里已有的 + 本批次内重复的，都算跳过
    seen = store.existing_signatures()
    pending: list[FailureCaseCreate] = []
    for case in cases:
        key = store.normalize_signature(case.error_signature)
        if key in seen:
            report.skipped_duplicates += 1
        else:
            seen.add(key)
            pending.append(case)

    # 只对"真正要入库的"做向量化，且一次性批量请求
    if pending:
        try:
            vectors = embedder.embed_texts([case.error_signature for case in pending])
            inserted = store.insert_batch(pending, vectors)
            report.inserted = len(inserted)
        except Exception as exc:  # noqa: BLE001 —— 批处理要把失败收敛成报告，而不是让脚本崩掉
            logger.exception("批量入库失败")
            report.failed.append(f"批量入库失败: {exc}")

    logger.info(
        "入库完成: 文件 {} / 入库 {} / 跳过重复 {} / 失败 {}",
        report.total_files,
        report.inserted,
        report.skipped_duplicates,
        len(report.failed),
    )
    return report
