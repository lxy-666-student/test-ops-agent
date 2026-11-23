"""TypedChatClient：确保平台层拿到的是契约对象，而不是原始 dict。"""
from src.test_ops_agent.platform.repair_models import (
    AssistantReply,
    SystemPrompt,
    UserQuestion,
)
from src.test_ops_agent.platform.typed_chat import TypedChatClient


class FakeLLM:
    def chat_with_tools(self, messages, tools):
        assert messages[0] == {"role": "system", "content": "system"}
        assert messages[1] == {"role": "user", "content": "问题"}
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "finish",
                        "arguments": '{"success": true, "root_cause": "ok"}',
                    },
                }
            ],
        }


def test_chat_returns_contract():
    reply = TypedChatClient(FakeLLM()).chat(
        [SystemPrompt(content="system"), UserQuestion(content="问题")],
        [],
    )
    assert isinstance(reply, AssistantReply)
    assert reply.tool_calls[0].name == "finish"
    assert reply.tool_calls[0].arguments["success"] is True
