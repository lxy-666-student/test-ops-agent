"""上下文构建：决定"把会话的哪一部分发给模型"。

核心原则：
- 完整会话存给人看，模型只看 摘要 + 结构化事实 + 最近 N 轮；
- 按字符预算裁剪，绝不把整个会话塞进 prompt；
- 历史轮次只保留"用户问题 + 结论"，不重复工具日志。
"""
from .repair_models import AgentMessage, AssistantReply, SystemPrompt, UserQuestion
from .session_models import Session


class ContextBuilder:
    def __init__(self, recent_rounds: int = 3) -> None:
        self.recent_rounds = recent_rounds

    def build(self, session: Session, current_question: str, system_prompt: str) -> list[AgentMessage]:
        """组装发给模型的消息列表。"""
        header_parts = [system_prompt]
        if session.summary:
            header_parts.append(f"[会话摘要]\n{session.summary}")
        context = session.context.to_prompt()
        if context:
            header_parts.append(f"[会话事实]\n{context}")

        header = "\n\n".join(header_parts)
        budget = max(session.max_context_chars - len(header) - len(current_question), 500)

        # 从最近的轮次往前取，直到预算用完；保证当前任务总在最后
        history: list[AgentMessage] = []
        for round_ in reversed(session.rounds[-self.recent_rounds :]):
            question = round_.user_question
            if question is None:
                continue
            pieces: list[AgentMessage] = [UserQuestion(content=question.content)]
            if round_.outcome:
                outcome = round_.outcome
                pieces.append(
                    AssistantReply(
                        content=(
                            f"[上一轮结论] success={outcome.claimed_success}; "
                            f"根因={outcome.root_cause}; 方案={outcome.solution}"
                        )
                    )
                )
            size = sum(len(piece.content) for piece in pieces)
            if size > budget:
                break
            history = pieces + history
            budget -= size

        return [
            SystemPrompt(content=header),
            *history,
            UserQuestion(content=current_question),
        ]


def build_session_summary(session: Session, max_chars: int = 800) -> str:
    """规则化摘要：把最近轮次的问题与结论压成短文本（不调用 LLM）。"""
    lines = []
    for round_ in session.rounds[-10:]:
        question = round_.user_question.content if round_.user_question else ""
        outcome = round_.outcome
        conclusion = outcome.root_cause if outcome else "无结论"
        lines.append(f"- 问: {question[:80]} | 结论: {conclusion[:100]}")
    text = "\n".join(lines)
    return text[-max_chars:]
