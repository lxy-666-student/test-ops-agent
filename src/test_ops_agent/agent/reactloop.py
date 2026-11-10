"""手写 ReAct 循环（V3.1，保留作为"理解本质"的教学版本）。

生产路径已迁到 graph.py（LangGraph）；这里只保留最朴素的
"思考 → 行动 → 观察"循环，方便对照理解框架到底替你做了什么。
"""
from loguru import logger

from ..config import get_settings
from ..llm import LLMClient, LLMError
from ..prompts import build_agent_system_prompt
from .agentaction import FINISH_ACTION
from .tools import registry


def agent_run(problem: str, max_retries: int = 5) -> str:
    logger.info("开始 agent_run，问题: {}，最大迭代: {}", problem, max_retries)
    messages = [
        {"role": "system", "content": build_agent_system_prompt()},
        {"role": "user", "content": problem},  # 问题必须是 user，不是 system
    ]

    with LLMClient(get_settings()) as client:  # 客户端复用，别在循环里反复新建
        for i in range(max_retries):
            logger.debug("第 {} 轮，消息数={}", i + 1, len(messages))

            try:
                action = client.agent_thought(messages)
            except LLMError as exc:
                messages.append(
                    {
                        "role": "user",
                        "content": f"[系统提示] 你的上次输出无效：{exc}，请重新决策",
                    }
                )
                continue

            logger.info("解析到动作: {}", action.action)
            messages.append({"role": "assistant", "content": action.model_dump_json()})

            if action.action == FINISH_ACTION:
                return action.action_input.get("root_cause", action.thought)

            observation = registry.execute(action.action, action.action_input)
            logger.info("工具观察: {}", observation)
            messages.append({"role": "user", "content": f"[工具观察] {observation}"})

    logger.warning("达到最大迭代次数 {}，任务未完成", max_retries)
    return "超过最大迭代次数，任务未完成"
