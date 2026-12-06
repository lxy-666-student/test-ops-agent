"""LLM 传输层 → 平台契约层的适配器。

分层原则：
- `LLMClient.chat_with_tools` 是**协议层**：输入/输出都是 OpenAI 原始 dict，
  因为它被 V1/V2/V3 共用，不应该依赖平台层的契约；
- `TypedChatClient` 是**边界适配器**：对平台层暴露契约对象，
  把 `to_openai_messages` / `from_openai` 的转换收敛到唯一入口。

这样业务代码（图节点）永远不接触原始 dict。
"""
from ..llm import LLMClient
from .message_codec import from_openai, to_openai_messages
from .repair_models import AgentMessage, AssistantReply
from .tracing import traceable


class TypedChatClient:
    def __init__(self, client: LLMClient) -> None:
        self._client = client

    @traceable("llm_chat", run_type="llm")
    def chat(self, messages: list[AgentMessage], tools: list[dict]) -> AssistantReply:
        """发送一轮对话，返回契约对象。"""
        raw = self._client.chat_with_tools(to_openai_messages(messages), tools)
        return from_openai(raw)
