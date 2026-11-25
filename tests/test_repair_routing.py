"""修复图路由语义：iteration 只计 agent 调用，finish 优先于上限。"""
from src.test_ops_agent.platform.repair_graph import (
    MAX_ITERATIONS,
    route_after_agent,
    route_after_verify,
)
from src.test_ops_agent.platform.repair_models import (
    AssistantReply,
    SystemPrompt,
    ToolCall,
    UserQuestion,
)


def _finish_state(iteration: int) -> dict:
    return {
        "messages": [
            SystemPrompt(content="system"),
            UserQuestion(content="question"),
            AssistantReply(
                tool_calls=[ToolCall(id="call_1", name="finish", arguments={})]
            ),
        ],
        "iteration": iteration,
        "case_ids": [],
        "error_signature": "",
    }


def test_finish_has_priority_over_budget():
    """即使到了上限，finish 也要先走 verify，而不是直接结束。"""
    assert route_after_agent(_finish_state(MAX_ITERATIONS)) == "verify"


def test_verification_failure_retries_when_budget_left():
    state = _finish_state(MAX_ITERATIONS - 1)
    state["verification"] = {"passed": False, "reason": "verification_failed"}
    assert route_after_verify(state) == "agent"


def test_verification_failure_ends_when_budget_exhausted():
    state = _finish_state(MAX_ITERATIONS)
    state["verification"] = {"passed": False, "reason": "verification_failed"}
    assert route_after_verify(state) == "end"
