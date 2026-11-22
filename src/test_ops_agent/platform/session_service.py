"""会话服务：把"多轮会话 + 修复图"串起来。

一轮 = 用户问题 → 构建上下文 → 执行修复图 → 追加到会话 → 更新摘要/事实。
"""
from typing import Callable

from .context_builder import ContextBuilder, build_session_summary
from .repair_graph import run_repair_graph
from .repair_models import GraphRunResult
from .session_models import Session, SessionContext, SessionSummary
from .session_store import SessionStore


class SessionService:
    def __init__(
        self,
        store: SessionStore,
        builder: ContextBuilder | None = None,
        graph_runner=run_repair_graph,
    ) -> None:
        self._store = store
        self._builder = builder or ContextBuilder()
        self._graph_runner = graph_runner

    # ---- 会话管理 ----
    def create(self, title: str, context: SessionContext | None = None) -> Session:
        return self._store.create(title, context=context)

    def get(self, session_id: str) -> Session:
        return self._store.get(session_id)

    def list_sessions(self, limit: int = 50) -> list[SessionSummary]:
        # 不要叫 list：类体里会遮蔽内置 list，导致后面的 list[...] 注解报错
        return self._store.list(limit=limit)

    def update_context(self, session_id: str, **updates) -> Session:
        session = self._store.get(session_id)
        context = session.context.model_copy(update=updates)
        self._store.update_context(session_id, context)
        return self._store.get(session_id)

    # ---- 执行一轮 ----
    def run_round(
        self,
        session_id: str,
        user_question: str,
        *,
        system_prompt: str,
        verify_fn: Callable[[], object],
        tool_registry=None,
        case_writer=None,
        error_signature: str = "",
        case_ids: list[str] | None = None,
    ) -> tuple[Session, GraphRunResult]:
        session = self._store.get(session_id)
        messages = self._builder.build(session, user_question, system_prompt)

        result = self._graph_runner(
            user_question,
            verify_fn,
            case_writer,
            error_signature=error_signature,
            case_ids=case_ids,
            tool_registry=tool_registry,
            system_prompt=system_prompt,
            initial_messages=messages,
        )

        self._store.append_round(session_id, result.agent_round)
        session = self._store.get(session_id)

        # 轮次变多时，用规则摘要压缩早期对话（不调用 LLM）
        if len(session.rounds) > self._builder.recent_rounds:
            self._store.update_summary(session_id, build_session_summary(session))

        # 把最近一次结果写进结构化事实，供下一轮使用
        if result.agent_round.outcome:
            context = session.context.model_copy(
                update={
                    "last_failure": result.verification_message
                    or result.agent_round.outcome.root_cause
                }
            )
            self._store.update_context(session_id, context)

        return self._store.get(session_id), result
