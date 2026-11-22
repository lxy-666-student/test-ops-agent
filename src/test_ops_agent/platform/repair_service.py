"""修复服务：分组 → 评估 → 修复图（agent/verify/persist）。

职责边界：
- 平台负责"判"（verify 节点重跑用例），Agent 负责"修"；
- 验证通过后由图的 persist 节点沉淀；
- 规则判定不可修的组，不调用 Agent，避免烧 token。
"""
import uuid
from dataclasses import dataclass, field

from ..memory.autowrite import CaseWriter
from .agent_runner import build_user_question
from .assessment import assess_failure
from .model import TestCase
from .repair_graph import run_repair_graph
from .repair_models import (
    FailedCaseDetail,
    FailureGroup,
    RepairResult,
    RepairStatus,
)
from .result import CaseResult, RunResult
from .run_store import RunStore
from .runner import run_cases

_STATUS_MESSAGE = {
    "repaired": "修复后重跑通过",
    "verification_failed": "Agent 声称成功，但重跑仍失败",
    "repair_failed": "Agent 未能完成修复",
    "unfixable": "当前工具无法修复，建议人工处理",
}


@dataclass
class RunContext:
    """一次运行的上下文：完整用例 + 环境 + 结果（验证重跑要用）。"""

    cases: list[TestCase]
    env: dict[str, str]
    result: RunResult
    cases_by_id: dict[str, TestCase] = field(init=False)

    def __post_init__(self) -> None:
        self.cases_by_id = {case.id: case for case in self.cases}


class RepairService:
    def __init__(
        self,
        case_writer: CaseWriter | None = None,
        graph_runner=run_repair_graph,
        run_store: RunStore | None = None,
    ) -> None:
        self._runs: dict[str, RunContext] = {}
        self._case_writer = case_writer
        self._graph_runner = graph_runner
        self._run_store = run_store

    # ---- 运行与分组 ----
    def start_run(self, cases: list[TestCase], env: dict[str, str]) -> tuple[str, RunResult]:
        run = run_cases(cases, env)
        if self._run_store is not None:
            run_id = self._run_store.save(list(cases), dict(env), run)
        else:
            run_id = f"run_{uuid.uuid4().hex[:8]}"
        self._runs[run_id] = RunContext(cases=list(cases), env=dict(env), result=run)
        return run_id, run

    def load_run(self, run_id: str) -> RunContext:
        """从内存或 SQLite 恢复运行上下文（支持服务重启后继续修复）。"""
        if run_id in self._runs:
            return self._runs[run_id]
        if self._run_store is None:
            raise ValueError(f"未知 run_id: {run_id}")
        cases, env, result = self._run_store.get(run_id)
        context = RunContext(cases=cases, env=env, result=result)
        self._runs[run_id] = context
        return context

    def build_groups(self, run: RunResult) -> list[FailureGroup]:
        groups: dict[tuple[str, int | None], FailureGroup] = {}

        for item in run.results:
            if item.passed:
                continue
            key = (item.error_type, item.status_code if item.error_type == "assertion" else None)
            fixability, reason = assess_failure(item.error_type, item.status_code)
            if key not in groups:
                groups[key] = FailureGroup(
                    group_id=f"group_{len(groups) + 1}",
                    error_type=item.error_type,
                    fixability=fixability,
                    fixability_reason=reason,
                )
            groups[key].cases.append(self._to_detail(item))

        return list(groups.values())

    @staticmethod
    def _to_detail(item: CaseResult) -> FailedCaseDetail:
        return FailedCaseDetail(
            case_id=item.case_id,
            name=item.name,
            request_line=item.request_line,
            expected="; ".join(item.failed_checks) or "-",
            actual=f"status={item.status_code}, error_type={item.error_type}",
            error_type=item.error_type,
            response_snippet=item.response_snippet,
        )

    # ---- 修复 ----
    def repair(
        self,
        run_id: str,
        group_ids: list[str] | None = None,
        case_ids: list[str] | None = None,
        env_hint: str = "",
    ) -> list[RepairResult]:
        context = self.load_run(run_id)

        groups = self._select(self.build_groups(context.result), group_ids, case_ids)
        results: list[RepairResult] = []

        for group in groups:
            for detail in group.cases:
                detail.status = "running"

            if group.fixability == "likely_unfixable":
                for detail in group.cases:
                    detail.status = "unfixable"
                results.append(self._build_result(group, "unfixable"))
                continue

            group_cases = [context.cases_by_id[detail.case_id] for detail in group.cases]
            verify_fn = lambda: run_cases(group_cases, context.env)  # noqa: E731

            graph_result = self._graph_runner(
                build_user_question(group, env_hint),
                verify_fn,
                self._case_writer,
                error_signature=f"{group.cases[0].name}: {group.cases[0].actual}",
                case_ids=[detail.case_id for detail in group.cases],
            )

            status = graph_result.status
            for detail in group.cases:
                detail.status = status

            results.append(
                RepairResult(
                    group_id=group.group_id,
                    case_ids=[detail.case_id for detail in group.cases],
                    status=status,
                    fixability=group.fixability,
                    fixability_reason=group.fixability_reason,
                    outcome=graph_result.agent_round.outcome,
                    verification_passed=graph_result.verification_passed,
                    verification_message=graph_result.verification_message,
                    attempts=1,
                    message=_STATUS_MESSAGE.get(status, ""),
                    agent_round=graph_result.agent_round,
                )
            )

        return results

    @staticmethod
    def _select(
        groups: list[FailureGroup],
        group_ids: list[str] | None,
        case_ids: list[str] | None,
    ) -> list[FailureGroup]:
        if group_ids:
            wanted = set(group_ids)
            return [group for group in groups if group.group_id in wanted]
        if case_ids:
            wanted = set(case_ids)
            return [
                group
                for group in groups
                if any(detail.case_id in wanted for detail in group.cases)
            ]
        return groups

    @staticmethod
    def _build_result(group: FailureGroup, status: RepairStatus) -> RepairResult:
        return RepairResult(
            group_id=group.group_id,
            case_ids=[detail.case_id for detail in group.cases],
            status=status,
            fixability=group.fixability,
            fixability_reason=group.fixability_reason,
            attempts=0,
            message=_STATUS_MESSAGE.get(status, ""),
        )
