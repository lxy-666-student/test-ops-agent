"""平台修复图：agent → tools / verify → persist。

与 V3 的 agent/graph.py 的区别：
- 验证不写死容器检查，而是注入 verify_fn（平台重跑用例）；
- 持久化仍由 persist 节点完成，只有验证通过才进入；
- 消息用五类类型化契约，便于 UI 展示和复盘。

流程：
    START → agent ─┬─(finish)→ verify ─┬─(验证通过)→ persist → END
                   ├─(工具调用)→ tools → agent
                   └─(超限/无工具调用)→ END
"""
import uuid
from datetime import datetime
from functools import partial
from typing import Callable, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from loguru import logger
from pydantic import ValidationError

from ..agent.contracts import FinishPayload
from ..agent.tools import registry
from ..config import get_settings
from ..llm import LLMClient
from ..memory.autowrite import CaseWriter
from ..memory.schemas import FailureCaseCreate
from .agent_runner import REPAIR_SYSTEM_PROMPT
from .repair_models import (
    AgentMessage,
    AgentRound,
    AssistantReply,
    ErrorFeedback,
    GraphRunResult,
    RepairOutcome,
    SystemPrompt,
    ToolResult,
    UserQuestion,
)
from .result import RunResult
from .tracing import traceable
from .typed_chat import TypedChatClient

# 最多调用 agent 的次数（不是 LLM token 计数）；verify 失败不额外占用预算
MAX_ITERATIONS = 8

VerifyFn = Callable[[], RunResult]


class RepairState(TypedDict):
    messages: list[AgentMessage]
    iteration: int  # 已调用的 agent 次数；只有 node_agent 会递增
    case_ids: list[str]
    error_signature: str
    verification: NotRequired[dict]
    persist_result: NotRequired[str]


_client: LLMClient | None = None


def _get_client() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient(get_settings())
    return _client


# ---------------- 节点 ----------------
def node_agent(
    state: RepairState,
    llm_client: LLMClient | None = None,
    tool_registry=None,
) -> dict:
    client = llm_client or _get_client()
    tools = tool_registry or registry
    try:
        # 平台层只接触契约对象；dict 转换收敛在 TypedChatClient 内部
        reply = TypedChatClient(client).chat(state["messages"], tools.openai_tools())
    except Exception as exc:  # noqa: BLE001 —— 一轮失败要记录，而不是崩掉整张图
        logger.exception("Agent 调用失败")
        return {
            "messages": state["messages"]
            + [ErrorFeedback(content=str(exc), source="runtime")],
            "iteration": state["iteration"] + 1,
        }

    messages = state["messages"] + [reply]
    if not reply.tool_calls:
        # 模型只输出文字、没有调用工具：强制它继续，直到调用 finish
        messages.append(
            ErrorFeedback(
                content="不要只输出文字。请调用工具继续排查，或调用 finish 提交结论。",
                source="validation",
            )
        )
    return {
        "messages": messages,
        "iteration": state["iteration"] + 1,
    }


def route_after_agent(state: RepairState) -> str:
    last = state["messages"][-1]
    if not isinstance(last, AssistantReply):
        # ErrorFeedback（例如"必须调用 finish"）→ 回到 agent 重试
        return "agent" if state["iteration"] < MAX_ITERATIONS else "end"
    if any(call.name == "finish" for call in last.tool_calls):
        return "verify"
    if last.tool_calls:
        return "tools" if state["iteration"] < MAX_ITERATIONS else "end"
    return "agent" if state["iteration"] < MAX_ITERATIONS else "end"


def node_tools(state: RepairState, tool_registry=None) -> dict:
    last = state["messages"][-1]
    if not isinstance(last, AssistantReply):
        return {
            "messages": state["messages"]
            + [ErrorFeedback(content="无法解析的动作", source="validation")]
        }

    tools = tool_registry or registry
    results = []
    for call in last.tool_calls:
        if call.name == "finish":  # finish 由 verify 节点处理
            continue
        observation = tools.execute(call.name, call.arguments)
        logger.info("工具 {} 返回: {}", call.name, observation[:120])
        results.append(
            ToolResult(tool_call_id=call.id, name=call.name, content=observation[:2000])
        )
    return {"messages": state["messages"] + results}


def node_verify(state: RepairState, verify_fn: VerifyFn, tool_registry=None) -> dict:
    """解析 finish，并用平台用例重跑做事实核查。"""
    last = state["messages"][-1]
    responses = []
    finish_call = None
    tools = tool_registry or registry

    # 同一轮里并行的其他工具照常执行，保证每个 tool_call 都有响应
    for call in last.tool_calls:
        if call.name == "finish":
            finish_call = call
            continue
        observation = tools.execute(call.name, call.arguments)
        responses.append(
            ToolResult(tool_call_id=call.id, name=call.name, content=observation[:2000])
        )

    if finish_call is None:
        return {"verification": {"passed": False, "reason": "no_finish"}}

    try:
        payload = FinishPayload.model_validate(finish_call.arguments)
    except ValidationError as exc:
        first = exc.errors()[0]
        responses.append(
            ToolResult(
                tool_call_id=finish_call.id,
                name="finish",
                content=f"参数不合规: {first['loc']} {first['msg']}，请重新提交",
            )
        )
        return {
            "messages": state["messages"] + responses,
            "verification": {"passed": False, "reason": "invalid_finish"},
        }

    if not payload.success:
        responses.append(
            ToolResult(
                tool_call_id=finish_call.id, name="finish", content="已记录失败结论"
            )
        )
        return {
            "messages": state["messages"] + responses,
            "verification": {
                "passed": False,
                "reason": "agent_reported_failure",
                "outcome": payload.model_dump(),
            },
        }

    # 平台事实核查：重跑用例
    result = verify_fn()
    passed = result.ok
    responses.append(
        ToolResult(
            tool_call_id=finish_call.id,
            name="finish",
            content=("验证通过: " if passed else "验证失败: ") + result.summary(),
        )
    )
    if passed:
        return {
            "messages": state["messages"] + responses,
            "verification": {
                "passed": True,
                "message": result.summary(),
                "outcome": payload.model_dump(),
            },
        }

    return {
        "messages": state["messages"] + responses,
        "verification": {
            "passed": False,
            "reason": "verification_failed",
            "message": result.summary(),
            "outcome": payload.model_dump(),
        },
    }


def route_after_verify(state: RepairState) -> str:
    verification = state.get("verification", {})
    if verification.get("passed"):
        return "persist"
    if verification.get("reason") in {"invalid_finish", "verification_failed"} and (
        state["iteration"] < MAX_ITERATIONS
    ):
        return "agent"
    return "end"


def node_persist(state: RepairState, case_writer: CaseWriter | None = None) -> dict:
    """只有验证通过才会走到这里。"""
    if case_writer is None:
        return {"persist_result": "disabled"}

    data = state.get("verification", {}).get("outcome") or {}
    case = FailureCaseCreate(
        error_signature=state["error_signature"][:500],
        category=data.get("category", "环境问题"),
        root_cause=data.get("root_cause", ""),
        solution=data.get("solution", ""),
        outcome="success",
        source="auto",
    )
    result = case_writer.write(case)
    logger.info("修复案例沉淀: {}", result)
    return {"persist_result": result}


# ---------------- 构图 ----------------
def build_repair_graph(
    verify_fn: VerifyFn,
    case_writer: CaseWriter | None = None,
    llm_client: LLMClient | None = None,
    tool_registry=None,
):
    graph = StateGraph(RepairState)
    graph.add_node(
        "agent", partial(node_agent, llm_client=llm_client, tool_registry=tool_registry)
    )
    graph.add_node("tools", partial(node_tools, tool_registry=tool_registry))
    graph.add_node(
        "verify", partial(node_verify, verify_fn=verify_fn, tool_registry=tool_registry)
    )
    graph.add_node("persist", partial(node_persist, case_writer=case_writer))

    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "verify": "verify", "agent": "agent", "end": END},
    )
    graph.add_edge("tools", "agent")
    graph.add_conditional_edges(
        "verify", route_after_verify, {"persist": "persist", "agent": "agent", "end": END}
    )
    graph.add_edge("persist", END)
    return graph.compile()


@traceable("repair_graph", run_type="chain")
def run_repair_graph(
    question: str,
    verify_fn: VerifyFn,
    case_writer: CaseWriter | None = None,
    error_signature: str = "",
    case_ids: list[str] | None = None,
    tool_registry=None,
    system_prompt: str = REPAIR_SYSTEM_PROMPT,
    initial_messages: list[AgentMessage] | None = None,
) -> GraphRunResult:
    """执行一次修复图，返回类型化结果。

    initial_messages 由 ContextBuilder 生成（多轮会话）；不传则使用
    system_prompt + question 组成的第一轮消息。
    """
    started = datetime.now()
    graph = build_repair_graph(verify_fn, case_writer, tool_registry=tool_registry)
    messages = initial_messages or [
        SystemPrompt(content=system_prompt),
        UserQuestion(content=question),
    ]
    final = graph.invoke(
        {
            "messages": messages,
            "iteration": 0,
            "case_ids": case_ids or [],
            "error_signature": error_signature,
        }
    )

    verification = final.get("verification", {})
    data = verification.get("outcome")
    outcome = None
    if data:
        outcome = RepairOutcome(
            claimed_success=bool(data.get("success", False)),
            root_cause=data.get("root_cause", ""),
            solution=data.get("solution", ""),
            evidence=data.get("evidence", ""),
            suggestions=data.get("suggestions", []),
        )

    if verification.get("passed"):
        status = "repaired"
    elif verification.get("reason") == "agent_reported_failure":
        status = "repair_failed"
    elif verification.get("reason") == "verification_failed":
        status = "verification_failed"
    else:
        status = "repair_failed"

    agent_round = AgentRound(
        round_id=f"round_{uuid.uuid4().hex[:8]}",
        messages=final["messages"],
        outcome=outcome,
        exception=None,
        started_at=started,
        finished_at=datetime.now(),
    )

    return GraphRunResult(
        agent_round=agent_round,
        status=status,
        verification_passed=verification.get("passed"),
        verification_message=verification.get("message", ""),
        persist_result=final.get("persist_result", ""),
    )
