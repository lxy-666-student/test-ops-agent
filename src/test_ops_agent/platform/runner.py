"""批量执行用例：一条失败/异常不影响其他条。"""
import time

from loguru import logger

from .executor import execute_case
from .model import TestCase
from .result import CaseResult, RunResult


def run_cases(cases: list[TestCase], env: dict[str, str]) -> RunResult:
    started = time.perf_counter()
    results: list[CaseResult] = []

    for case in cases:
        try:
            results.append(execute_case(case, env))
        except Exception as exc:  # noqa: BLE001 —— 单条用例的意外不能拖垮整批
            logger.exception("用例 {} 执行异常", case.id)
            results.append(
                CaseResult(
                    case_id=case.id,
                    name=case.name,
                    passed=False,
                    error_type="exception",
                    error_message=f"执行异常: {exc}",
                )
            )

    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    run = RunResult(results=results)
    logger.info("批量执行完成: {}，总耗时 {}ms", run.summary(), duration_ms)
    return run
