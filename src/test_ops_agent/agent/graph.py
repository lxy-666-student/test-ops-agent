"""LangGraph 版自愈 Agent（V4.0）：原生 Function Calling + 验证 + 自动沉淀。

与 V3 的 JSON 动作协议相比，最大的变化在**协议层**：
- 工具以 JSON Schema 通过 API 的 `tools` 参数下发；
- 模型返回标准 `tool_calls`，工具结果用 `role=tool` + `tool_call_id` 回填；
- 不再解析模型输出的 JSON 字符串，也不再靠提示词约束动作名。

流程图：

    START → agent ─┬─(调用 finish)→ verify ─┬─(事实核查通过)→ persist → END
                   │                        └─(核查失败)→ agent（把事实喂回）
                   ├─(调用工具)──→ tools ──→ agent
                   └─(超限/无工具调用)──→ END

设计要点：
- finish 不等于成功：模型也可能"放弃并 finish"，必须区分；
- 验证是代码做的事实核查（查容器真实状态），不是 LLM 自述；
- 沉淀用依赖注入（CaseWriter 可为 None），没有数据库时图依然能跑。
"""
import json
from functools import partial
from typing import NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from loguru import logger
from pydantic import ValidationError

from ..config import get_settings
from ..llm import LLMClient, LLMError
from ..memory.autowrite import CaseWriter
from ..memory.schemas import FailureCaseCreate
from ..prompts import build_native_agent_prompt
from .contracts import FinishPayload
from .tools import container_is_running, registry

MAX_ITERATIONS = 6
FINISH = "finish"

_client: LLMClient | None = None


def _get_client() -> LLMClient:
    """懒加载：import 本模块不要求 API Key 已配置。"""
    global _client
    if _client is None:
        _client = LLMClient(get_settings())
    return _client


class AgentState(TypedDict):
    messages: list  # OpenAI 消息格式（含 tool_calls / role=tool）
    iteration: int
    verification: NotRequired[dict]
    persist_result: NotRequired[str]


# ---------------- 内部工具函数 ----------------
def _last_assistant(state: AgentState) -> dict | None:
    last = state["messages"][-1]
    return last if last.get("role") == "assistant" else None


def _tool_calls(message: dict | None) -> list[dict]:
    return (message or {}).get("tool_calls") or []


def _parse_args(call: dict) -> dict:
    """tool_call.arguments 是 JSON 字符串，解析失败按空参数处理（工具会返回参数错误）。"""
    try:
        return json.loads(call["function"].get("arguments") or "{}")
    except json.JSONDecodeError:
        return {}


def _find_finish_call(messages: list) -> dict | None:
    """从后往前找最近一次 finish 调用。"""
    for message in reversed(messages):
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            if call["function"]["name"] == FINISH:
                return call
    return None


def _container_name(state: AgentState, payload: FinishPayload) -> str:
    """定位要验证的容器：优先 finish 声明，其次历史工具调用，最后默认 mysql。"""
    if payload.container_name:
        return payload.container_name
    for message in reversed(state["messages"]):
        for call in message.get("tool_calls") or []:
            name = _parse_args(call).get("container_name")
            if name:
                return name
    return "mysql"


# ---------------- 节点 ----------------
def node_agent(state: AgentState) -> dict:
    """一次模型调用，返回 assistant message（可能包含 tool_calls）。"""
    try:
        message = _get_client().chat_with_tools(state["messages"], registry.openai_tools())
    except LLMError as exc:
        return {
            "messages": state["messages"]
            + [{"role": "user", "content": f"[系统提示] 模型调用失败: {exc}"}],
            "iteration": state["iteration"] + 1,
        }

    # 规范化后回传：去掉 DashScope 附带的 index 等非标准字段
    clean: dict = {"role": "assistant", "content": message.get("content") or ""}
    calls = message.get("tool_calls") or []
    if calls:
        clean["tool_calls"] = [
            {
                "id": call["id"],
                "type": "function",
                "function": {
                    "name": call["function"]["name"],
                    "arguments": call["function"]["arguments"],
                },
            }
            for call in calls
        ]
    return {
        "messages": state["messages"] + [clean],
        "iteration": state["iteration"] + 1,
    }


def route_after_agent(state: AgentState) -> str:
    """有 finish → 验证；有其他工具 → 执行；都没有 → 结束。"""
    message = _last_assistant(state)
    if message is None:
        return "agent" if state["iteration"] < MAX_ITERATIONS else "end"

    calls = _tool_calls(message)
    if any(call["function"]["name"] == FINISH for call in calls):
        return "verify"  # finish 优先于迭代上限
    if calls:
        return "tools" if state["iteration"] < MAX_ITERATIONS else "end"
    return "end"


def node_tools(state: AgentState) -> dict:
    """执行工具，并按协议回填 role=tool 消息（每个 tool_call 必须有响应）。"""
    message = _last_assistant(state)
    tool_messages = []
    for call in _tool_calls(message):
        name = call["function"]["name"]
        observation = registry.execute(name, _parse_args(call))
        logger.info("工具 {} 观察: {}", name, observation[:150])
        tool_messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": observation}
        )
    return {"messages": state["messages"] + tool_messages}


def node_verify(state: AgentState) -> dict:
    """事实核查：模型说成功不算数，代码查到的状态才算数。"""
    message = _last_assistant(state)
    calls = _tool_calls(message)
    responses = []
    finish_call = None

    # 同一轮里并行调用的其他工具照常执行，避免协议缺少 tool 响应
    for call in calls:
        if call["function"]["name"] == FINISH:
            finish_call = call
            continue
        responses.append(
            {
                "role": "tool",
                "tool_call_id": call["id"],
                "content": registry.execute(call["function"]["name"], _parse_args(call)),
            }
        )

    if finish_call is None:
        return {"verification": {"passed": False, "reason": "no_finish_call"}}

    try:
        payload = FinishPayload.model_validate(_parse_args(finish_call))
    except ValidationError as exc:
        responses.append(
            {
                "role": "tool",
                "tool_call_id": finish_call["id"],
                "content": f"参数不合规: {exc.errors()[0]['msg']}，请重新提交 finish",
            }
        )
        return {
            "messages": state["messages"] + responses,
            "verification": {"passed": False, "reason": "invalid_finish"},
            "iteration": state["iteration"] + 1,
        }

    if not payload.success:
        # 模型自认失败：不验证、不沉淀
        responses.append(
            {"role": "tool", "tool_call_id": finish_call["id"], "content": "已记录失败结论"}
        )
        return {
            "messages": state["messages"] + responses,
            "verification": {
                "passed": False,
                "reason": "agent_reported_failure",
                "evidence": payload.evidence,
            },
        }

    container = _container_name(state, payload)
    passed, evidence = container_is_running(container)
    responses.append(
        {
            "role": "tool",
            "tool_call_id": finish_call["id"],
            "content": ("验证通过: " if passed else "验证失败: ") + evidence,
        }
    )
    if passed:
        return {
            "messages": state["messages"] + responses,
            "verification": {"passed": True, "evidence": evidence, "container": container},
        }

    # 核查失败：把事实作为 tool 结果喂回，让模型继续处理
    return {
        "messages": state["messages"] + responses,
        "verification": {"passed": False, "reason": "fact_check_failed", "evidence": evidence},
        "iteration": state["iteration"] + 1,
    }


def route_after_verify(state: AgentState) -> str:
    verification = state.get("verification", {})
    if verification.get("passed"):
        return "persist"
    if verification.get("reason") in {"fact_check_failed", "invalid_finish"} and (
        state["iteration"] < MAX_ITERATIONS
    ):
        return "agent"
    return "end"


def node_persist(state: AgentState, case_writer: CaseWriter | None = None) -> dict:
    """把验证通过的修复沉淀为案例；未配置记忆时直接跳过。"""
    if case_writer is None:
        logger.debug("未配置 CaseWriter，跳过自动沉淀")
        return {"persist_result": "disabled"}

    finish_call = _find_finish_call(state["messages"])
    if finish_call is None:
        return {"persist_result": "failed"}
    payload = FinishPayload.model_validate(_parse_args(finish_call))

    problem = state["messages"][1]["content"] if len(state["messages"]) > 1 else ""
    case = FailureCaseCreate(
        error_signature=problem.strip()[:500],
        category=payload.category,
        root_cause=payload.root_cause,
        solution=payload.solution,
        outcome="success",
        source="auto",
    )
    result = case_writer.write(case)
    logger.info("自动沉淀结果: {}", result)
    return {"persist_result": result}


def build_graph(case_writer: CaseWriter | None = None):
    """构建图。case_writer 为 None 时，图只自愈、不沉淀。"""
    graph = StateGraph(AgentState)
    graph.add_node("agent", node_agent)
    graph.add_node("tools", node_tools)
    graph.add_node("verify", node_verify)
    graph.add_node("persist", partial(node_persist, case_writer=case_writer))

    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "agent": "agent", "verify": "verify", "end": END},
    )
    graph.add_edge("tools", "agent")
    graph.add_conditional_edges(
        "verify", route_after_verify, {"persist": "persist", "agent": "agent", "end": END}
    )
    graph.add_edge("persist", END)
    return graph.compile()


def initial_state(problem: str) -> dict:
    """构造初始状态（供脚本/API 调用）。"""
    return {
        "messages": [
            {"role": "system", "content": build_native_agent_prompt()},
            {"role": "user", "content": problem},
        ],
        "iteration": 0,
    }
