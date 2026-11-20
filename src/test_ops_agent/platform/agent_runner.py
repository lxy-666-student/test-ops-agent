"""平台层 Agent 执行器：原生 Function Calling，产出类型化的 AgentRound。

与 V3 的 graph.py 区别：
- 这里不负责验证（验证由平台重跑用例完成）；
- 消息用五类契约记录，便于 UI 展示和复盘；
- 只做"修复"，做完就返回结论。
"""
import uuid
from datetime import datetime

from loguru import logger
from pydantic import ValidationError

from ..agent.contracts import FinishPayload
from ..agent.tools import registry
from ..config import get_settings
from ..llm import LLMClient, LLMError
from .message_codec import from_openai, to_openai_messages
from .repair_models import (
    AgentRound,
    ErrorFeedback,
    RepairOutcome,
    SystemPrompt,
    ToolResult,
    UserQuestion,
)

REPAIR_SYSTEM_PROMPT = """你是测试环境自愈工程师，负责修复接口测试失败背后的环境问题。

你有 Docker 工具可用。工作原则：
1. 先排查再动手：先查容器状态/日志，再决定是否重启；
2. 只修复环境类问题（容器停止、端口占用等），不要尝试修改代码或配置；
3. 修复后必须调用 get_container_status 验证；
4. 完成后调用 finish 提交结论：success、root_cause、solution、evidence、category、container_name；
5. 如果判断当前工具无法修复（例如需要改代码），finish 时 success=false 并说明原因，不要反复尝试。
"""


def build_user_question(group, env_hint: str = "") -> str:
    """把失败分组转成模型可读的问题描述。"""
    lines = [
        f"接口测试失败，共 {len(group.cases)} 条用例，失败类型：{group.error_type}。",
    ]
    if env_hint:
        lines.append(f"环境提示：{env_hint}")
    lines.append("失败用例：")
    for case in group.cases:
        lines.append(f"- [{case.case_id}] {case.name}")
        lines.append(f"  请求：{case.request_line}")
        lines.append(f"  预期：{case.expected}")
        lines.append(f"  实际：{case.actual}")
        if case.response_snippet:
            lines.append(f"  响应片段：{case.response_snippet[:300]}")
    lines.append("请排查并修复。若当前工具无法修复，请用 finish 提交 success=false 并说明原因。")
    return "\n".join(lines)


def run_agent_round(user_question: str, max_iterations: int = 6) -> AgentRound:
    """执行一轮修复对话，返回完整的类型化记录。"""
    round_id = f"round_{uuid.uuid4().hex[:8]}"
    started = datetime.now()
    messages = [
        SystemPrompt(content=REPAIR_SYSTEM_PROMPT),
        UserQuestion(content=user_question),
    ]

    def finish_round(outcome: RepairOutcome | None, exception: str | None = None) -> AgentRound:
        return AgentRound(
            round_id=round_id,
            messages=messages,
            outcome=outcome,
            exception=exception,
            started_at=started,
            finished_at=datetime.now(),
        )

    try:
        with LLMClient(get_settings()) as client:
            for _ in range(max_iterations):
                raw = client.chat_with_tools(
                    to_openai_messages(messages), registry.openai_tools()
                )
                reply = from_openai(raw)
                messages.append(reply)

                if not reply.tool_calls:
                    return finish_round(
                        RepairOutcome(
                            claimed_success=False,
                            root_cause="Agent 未调用 finish 就结束了",
                            evidence=reply.content,
                        )
                    )

                finish_call = next(
                    (call for call in reply.tool_calls if call.name == "finish"), None
                )
                if finish_call is not None:
                    try:
                        payload = FinishPayload.model_validate(finish_call.arguments)
                    except ValidationError as exc:
                        first = exc.errors()[0]
                        messages.append(
                            ToolResult(
                                tool_call_id=finish_call.id,
                                name="finish",
                                content=f"参数不合规: {first['loc']} {first['msg']}，请重新提交",
                            )
                        )
                        continue

                    messages.append(
                        ToolResult(
                            tool_call_id=finish_call.id, name="finish", content="已接收结论"
                        )
                    )
                    return finish_round(
                        RepairOutcome(
                            claimed_success=payload.success,
                            root_cause=payload.root_cause,
                            solution=payload.solution,
                            evidence=payload.evidence,
                            suggestions=payload.suggestions,
                        )
                    )

                for call in reply.tool_calls:
                    observation = registry.execute(call.name, call.arguments)
                    logger.info("工具 {} 返回: {}", call.name, observation[:120])
                    messages.append(
                        ToolResult(
                            tool_call_id=call.id,
                            name=call.name,
                            content=observation[:2000],
                        )
                    )

            return finish_round(
                RepairOutcome(claimed_success=False, root_cause="超过最大迭代次数"),
                exception="超过最大迭代次数",
            )

    except Exception as exc:  # noqa: BLE001 —— 一轮失败要能被记录，而不是崩掉整批
        logger.exception("Agent 执行异常")
        messages.append(ErrorFeedback(content=str(exc), source="runtime"))
        return finish_round(
            RepairOutcome(claimed_success=False, root_cause="Agent 运行异常", evidence=str(exc)),
            exception=str(exc),
        )
