"""LLM 客户端：直连 OpenAI 兼容协议（DashScope / DeepSeek 通用）。

三个工程要点：
1. 用 httpx 直接实现 chat/completions 协议，而不是 SDK 一把梭
   —— 面试官问"你知道 SDK 底下发生了什么吗"，这就是答案；
2. tenacity 选择性重试：只重试"重试可能有效"的错误
   （网络抖动 / 超时 / 429 限流 / 5xx），4xx 一律不重试
   —— 重试一万次也改变不了 401，只会烧钱；
3. 每次重试前用 Loguru 记录日志 —— 线上排障可回溯。
"""
import json

import httpx
import tenacity
from loguru import logger
from pydantic import ValidationError

from .agent.agentaction import AgentAction
from .config import get_settings
from .models import DiagnosisResult
from .prompts import SYSTEM_PROMPT, build_user_prompt


class LLMError(RuntimeError):
    """LLM 调用失败（重试耗尽）或返回内容不合规时抛出的业务异常。"""


def _should_retry(exc: BaseException) -> bool:
    """重试策略：只重试"临时性故障"。"""
    # 网络层错误：连接失败 / 超时 —— 服务器可能只是暂时不可达
    if isinstance(exc, (httpx.ConnectError, httpx.TimeoutException)):
        return True
    # HTTP 层错误：限流与 5xx 是临时性过载；其余 4xx 是永久性错误，不重试
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {429, 500, 502, 503, 504}
    return False


def _log_retry_attempt(retry_state: tenacity.RetryCallState) -> None:
    """每次重试前记录日志：第几次尝试、失败原因、等待多久。"""
    exc = retry_state.outcome.exception()
    sleep = retry_state.next_action.sleep
    logger.warning(
        "LLM 调用失败（第 {attempt} 次尝试）：{exc}，{sleep:.1f}s 后重试",
        attempt=retry_state.attempt_number,
        exc=exc,
        sleep=sleep,
    )


def _extract_json_object(text: str) -> str:
    """从 LLM 返回中提取 JSON 对象（容忍 ```json 代码块包裹的意外情况）。"""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise json.JSONDecodeError("未找到 JSON 对象", text, 0)
    return text[start : end + 1]


class LLMClient:
    """OpenAI 兼容协议的 LLM 客户端。"""

    def __init__(self, settings=None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.llm_api_key:
            raise LLMError("未配置 LLM_API_KEY，请先在项目根目录的 .env 中填入 API Key")
        self._http = httpx.Client(
            base_url=self._settings.llm_base_url,
            timeout=self._settings.llm_timeout_seconds,
            headers={"Authorization": f"Bearer {self._settings.llm_api_key}"},
        )

    # ---- 资源管理：with 语句自动关闭连接，防止连接泄漏 ----
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "LLMClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _chat(self, messages: list[dict]) -> str:
        """发送一次 chat/completions 请求，返回 assistant 的文本内容。

        注意：请求路径用相对路径 "chat/completions"（不带前导 /），
        与 base_url 的 /compatible-mode/v1 前缀拼接成完整端点。
        """

        payload = {
            "model": self._settings.llm_model,
            "messages": messages,
            "temperature": 0.1,  # 低温度：诊断任务要求输出稳定，不需要创意
        }
        resp = self._http.post("chat/completions", json=payload)
        resp.raise_for_status()  # 非 2xx 抛 HTTPStatusError，交给重试策略判断
        return resp.json()["choices"][0]["message"]["content"]

    def agent_thought(self,message:dict)->AgentAction:

        retryer = tenacity.Retrying(
            retry=tenacity.retry_if_exception(_should_retry),
            wait=tenacity.wait_exponential(multiplier=1, min=1, max=30),
            stop=tenacity.stop_after_attempt(self._settings.llm_max_retries),
            before_sleep=_log_retry_attempt,
        )
        try:
            raw = retryer(self._chat, message)
        except tenacity.RetryError:
            raise LLMError(f"LLM 请求在重试 {self._settings.llm_max_retries} 次后仍然失败")
        return self._parse_thought(raw)

    def _post_chat(self, payload: dict) -> dict:
        """发送一次请求，返回原始 assistant message（可能包含 tool_calls）。"""
        resp = self._http.post("chat/completions", json=payload)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]

    def chat_with_tools(self, messages: list[dict], tools: list[dict]) -> dict:
        """原生 Function Calling：工具以 JSON Schema 通过 API 下发。

        **这是传输层，输入/输出都是 OpenAI 原始 dict。**
        领域/平台层不要直接使用它，请用 `platform.typed_chat.TypedChatClient`
        获得 `AssistantReply` 契约对象。

        返回标准 assistant message：
          - 要调用工具时：{"role": "assistant", "tool_calls": [{"id","type","function":{name,arguments}}]}
          - 直接回答时：  {"role": "assistant", "content": "..."}
        """
        payload = {
            "model": self._settings.llm_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.1,
        }
        retryer = tenacity.Retrying(
            retry=tenacity.retry_if_exception(_should_retry),
            wait=tenacity.wait_exponential(multiplier=1, min=1, max=30),
            stop=tenacity.stop_after_attempt(self._settings.llm_max_retries),
            before_sleep=_log_retry_attempt,
        )
        try:
            message = retryer(self._post_chat, payload)
        except tenacity.RetryError:
            raise LLMError(
                f"LLM 请求在重试 {self._settings.llm_max_retries} 次后仍然失败"
            ) from None

        calls = message.get("tool_calls") or []
        if calls:
            logger.info(
                "模型请求调用 {} 个工具: {}",
                len(calls),
                [call["function"]["name"] for call in calls],
            )
        return message

    def analyze_log(self, log_content: str, references: str = "") -> DiagnosisResult:
        """分析报错日志，返回通过 Schema 强校验的诊断结果。

        references: 由 memory 层检索并格式化好的历史案例文本；
                    默认空字符串，保持 V1/V2 调用方零改动。
        """
        logger.info(
            "开始 LLM 诊断，模型={}，日志长度={} 字符，参考资料={} 字",
            self._settings.llm_model,
            len(log_content),
            len(references),
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(log_content, references)},
        ]
        # 用 Retrying 对象而非装饰器：重试参数来自 .env，
        # 配置"数据化"后一眼能看到 min/max/次数，面试时也好讲
        retryer = tenacity.Retrying(
            retry=tenacity.retry_if_exception(_should_retry),
            wait=tenacity.wait_exponential(multiplier=1, min=1, max=30),
            stop=tenacity.stop_after_attempt(self._settings.llm_max_retries),
            before_sleep=_log_retry_attempt,
        )
        try:
            raw = retryer(self._chat, messages)
        except tenacity.RetryError:
            # 重试耗尽：把第三方异常翻译成我们自己的业务异常，
            # 调用方只需要关心 LLMError 一种错误
            raise LLMError(
                f"LLM 请求在重试 {self._settings.llm_max_retries} 次后仍然失败"
            ) from None
        return self._parse_response(raw)

    def _parse_thought(self, raw: str) -> AgentAction:
        try:
            data = json.loads(_extract_json_object(raw))
            return AgentAction.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMError("LLM 返回内容无法通过 Schema 校验") from exc

    def _parse_response(self, raw: str) -> DiagnosisResult:
        """把 LLM 的自然语言输出校验成 DiagnosisResult，失败即抛错。"""
        try:
            data = json.loads(_extract_json_object(raw))
            return DiagnosisResult.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.error(
                "LLM 返回内容不符合 Schema：{}，原始返回前 200 字符：{}",
                exc,
                raw[:200],
            )
            raise LLMError("LLM 返回内容无法通过 Schema 校验（详见日志）") from exc
