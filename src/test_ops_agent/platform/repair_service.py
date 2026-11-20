"""修复服务：分组 → 评估 → Agent → 重跑验证 → 沉淀。

职责边界：
- 平台负责"判"（重跑用例），Agent 负责"修"；
- 只有平台验证通过，才把这次修复沉淀为案例；
- 规则判定不可修的组，不调用 Agent，避免烧 token。
"""
import uuid
from dataclasses import dataclass, field

from loguru import logger

from ..memory.autowrite import CaseWriter
from ..memory.schemas import FailureCaseCreate
from .agent_runner import build_user_question, run_agent_round
from .assessment import assess_failure
from .model import TestCase
from .repair_models import (
    AgentRound,
    FailedCaseDetail,
    FailureGroup,
    RepairOutcome,
    RepairResult,
    RepairStatus,
)
from .result import CaseResult, RunResult
from .runner import run_cases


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
    def __init__(self, case_writer: CaseWriter | None = None, agent_runner=run_agent_round) -> None:
        self._runs: dict[str, RunContext] = {}
        self._case_writer = case_writer
        self._agent_runner = agent_runner

    # ---- 运行与分组 ----
    def start_run(self, cases: list[TestCase], env: dict[str, str]) -> tuple[str, RunResult]:
        """执行一次用例，保存上下文，返回 run_id。"""
        run = run_cases(cases, env)
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        self._runs[run_id] = RunContext(cases=list(cases), env=dict(env), result=run)
        return run_id, run

    def build_groups(self, run: RunResult) -> list[FailureGroup]:
        """按 (error_type, status_code) 分组，并做修复评估。"""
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
        context = self._runs.get(run_id)
        if context is None:
            raise ValueError(f"未知 run_id: {run_id}")

        groups = self._select(self.build_groups(context.result), group_ids, case_ids)
        results: list[RepairResult] = []

        for group in groups:
            for detail in group.cases:
                detail.status = "running"

            # 规则判定不可修：不调用 Agent
            if group.fixability == "likely_unfixable":
                for detail in group.cases:
                    detail.status = "unfixable"
                results.append(
                    self._build_result(group, "unfixable", message=group.fixability_reason)
                )
                continue

            question = build_user_question(group, env_hint)
            agent_round = self._agent_runner(question)
            outcome = agent_round.outcome

            if outcome is None or not outcome.claimed_success:
                for detail in group.cases:
                    detail.status = "repair_failed"
                results.append(
                    self._build_result(
                        group,
                        "repair_failed",
                        outcome=outcome,
                        agent_round=agent_round,
                        message="Agent 未能完成修复",
                    )
                )
                continue

            # 平台验证：重跑该组用例
            group_cases = [context.cases_by_id[detail.case_id] for detail in group.cases]
            verification = run_cases(group_cases, context.env)

            if verification.ok:
                for detail in group.cases:
                    detail.status = "repaired"
                self._persist(group, outcome)
                results.append(
                    self._build_result(
                        group,
                        "repaired",
                        outcome=outcome,
                        agent_round=agent_round,
                        verification=verification,
                        message="修复后重跑通过",
                    )
                )
            else:
                for detail in group.cases:
                    detail.status = "verification_failed"
                results.append(
                    self._build_result(
                        group,
                        "verification_failed",
                        outcome=outcome,
                        agent_round=agent_round,
                        verification=verification,
                        message="Agent 声称成功，但重跑仍失败",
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
    def _build_result(
        group: FailureGroup,
        status: RepairStatus,
        outcome: RepairOutcome | None = None,
        agent_round: AgentRound | None = None,
        verification: RunResult | None = None,
        message: str = "",
    ) -> RepairResult:
        return RepairResult(
            group_id=group.group_id,
            case_ids=[detail.case_id for detail in group.cases],
            status=status,
            fixability=group.fixability,
            fixability_reason=group.fixability_reason,
            outcome=outcome,
            verification_passed=None if verification is None else verification.ok,
            verification_message="" if verification is None else verification.summary(),
            attempts=1,
            message=message,
            agent_round=agent_round,
        )

    def _persist(self, group: FailureGroup, outcome: RepairOutcome) -> None:
        """只有验证通过的修复才沉淀。"""
        if self._case_writer is None:
            logger.debug("未配置 CaseWriter，跳过沉淀")
            return

        detail = group.cases[0]
        case = FailureCaseCreate(
            error_signature=f"{detail.name}: {detail.actual}"[:500],
            category="环境问题",
            root_cause=outcome.root_cause,
            solution=outcome.solution,
            outcome="success",
            source="auto",
        )
        result = self._case_writer.write(case)
        logger.info("修复案例沉淀: {}", result)
