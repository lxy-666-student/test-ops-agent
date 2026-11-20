"""领域消息 ↔ OpenAI 协议的转换（只在调用 LLM 的边界使用）。"""
import json

from .repair_models import (
    AgentMessage,
    AssistantReply,
    ErrorFeedback,
    SystemPrompt,
    ToolCall,
    ToolResult,
    UserQuestion,
)


def to_openai(message: AgentMessage) -> dict:
    """领域消息 → OpenAI message。"""
    if isinstance(message, SystemPrompt):
        return {"role": "system", "content": message.content}

    if isinstance(message, UserQuestion):
        return {"role": "user", "content": message.content}

    if isinstance(message, AssistantReply):
        data: dict = {"role": "assistant", "content": message.content}
        if message.tool_calls:
            data["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=False),
                    },
                }
                for call in message.tool_calls
            ]
        return data

    if isinstance(message, ToolResult):
        return {
            "role": "tool",
            "tool_call_id": message.tool_call_id,
            "content": message.content,
        }

    if isinstance(message, ErrorFeedback):
        # OpenAI 没有 error 角色，用 system 承载，但保留来源前缀
        return {"role": "system", "content": f"[{message.source}] {message.content}"}

    raise TypeError(f"未知消息类型: {type(message).__name__}")


def to_openai_messages(messages: list[AgentMessage]) -> list[dict]:
    return [to_openai(message) for message in messages]


def from_openai(data: dict) -> AssistantReply:
    """OpenAI 返回的 assistant message → 领域消息（只会是 AssistantReply）。"""
    calls = [
        ToolCall(
            id=call["id"],
            name=call["function"]["name"],
            arguments=json.loads(call["function"].get("arguments") or "{}"),
        )
        for call in data.get("tool_calls") or []
    ]
    return AssistantReply(content=data.get("content") or "", tool_calls=calls)
