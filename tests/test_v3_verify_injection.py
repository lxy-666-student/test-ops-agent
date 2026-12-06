"""V3 演示图的验证必须由外部注入，不能在图里写死容器检查。"""
import json

from src.test_ops_agent.agent.graph import VerifyResult, node_verify


def _state(success: bool = True) -> dict:
    payload = {
        "success": success,
        "root_cause": "c",
        "solution": "s",
        "evidence": "e",
        "category": "环境问题",
    }
    return {
        "messages": [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "question"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "finish",
                            "arguments": json.dumps(payload),
                        },
                    }
                ],
            },
        ],
        "iteration": 1,
    }


def test_verify_uses_injected_result():
    result = node_verify(_state(), verify_fn=lambda: VerifyResult(True, "test passed"))
    assert result["verification"]["passed"] is True
    assert "验证通过" in result["messages"][-1]["content"]
    assert "test passed" in result["messages"][-1]["content"]


def test_verify_failure_feeds_back():
    result = node_verify(_state(), verify_fn=lambda: VerifyResult(False, "test failed"))
    assert result["verification"]["passed"] is False
    assert result["verification"]["reason"] == "fact_check_failed"
    assert "验证失败" in result["messages"][-1]["content"]
