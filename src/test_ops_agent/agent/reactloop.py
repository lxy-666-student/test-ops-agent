from loguru import logger

from .tools import ACTION_DICT
from ..config import  get_settings
from ..llm import LLMClient, LLMError
from ..prompts import SYSTEM_AGENT_PROMPT


def agent_run(problem: str, max_retries: int = 5):
    logger.info(f"开始 agent_run，问题: {problem}，最大重试次数: {max_retries}")

    messages = [
        {"role": "system", "content": SYSTEM_AGENT_PROMPT},
        {"role": "system", "content": problem},
    ]
    settings = get_settings()

    for i in range(max_retries):
        logger.debug(f"第 {i + 1} 次尝试，当前消息列表: {messages}")

        try:
            with LLMClient(settings) as client:
                raw = client.agent_thought(messages)
            logger.debug(f"LLM 原始响应: {raw}")
        except LLMError as e:
            logger.exception(f"LLM 调用出错: {e}")
            error = f"运行报错: {e}"
            messages.append({
                "role": "user",
                "content": f"[系统提示] 你的上次输出无效：{e}，请重新决策"
            })
            continue

        action = raw.action
        logger.info(f"解析到动作: {action}")

        if action == "finish":
            logger.info(f"动作 finish，返回思考结果: {raw.thought}")
            messages.append({"role": "assistant", "content": raw})
            return raw.thought

        fn = ACTION_DICT.get(action)
        if not fn:
            logger.warning(f"未知动作 {action}，可选: {list(ACTION_DICT)}")
            messages.append({
                "role": "user",
                "content": f"[系统提示] 未知动作 {action}，可选: {list(ACTION_DICT)}"
            })
            continue

        logger.info(f"执行工具: {action}，参数: {raw.action_input}")
        ob = fn(**raw.action_input)
        logger.info(f"工具观察结果: {ob}")

        messages.append({"role": "assistant", "content": raw.model_dump_json()})
        messages.append({"role": "user", "content": f"[工具观察] {ob}"})

    logger.warning(f"达到最大重试次数 {max_retries}，未完成。")