"""LangGraph 版自愈 Agent（V4.0）：验证 + 自动沉淀。

在 V3.2 的"思考-行动-观察"图上新增两个节点，形成完整闭环：

    START → agent ─┬─(finish)→ verify ─┬─(事实核查通过)→ persist → END
                   │                   └─(核查失败)→ agent（把事实喂回）
                   ├─(工具)──→ tools ──→ agent
                   └─(超限)──→ END

设计要点（面试可讲）：
- finish 不等于成功：Agent 也可能"放弃并 finish"，必须区分；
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
from ..llm import LLMClient, LLMError, _extract_json_object
from ..memory.autowrite import CaseWriter
from ..memory.schemas import FailureCaseCreate
from ..prompts import build_agent_system_prompt
from .agentaction import FINISH_ACTION, AgentAction, FinishPayload
from .tools import container_is_running, registry

MAX_ITERATIONS = 5

_client: LLMClient | None = None


def _get_client() -> LLMClient:
    """懒加载：import 本模块不要求 API Key 已配置（测试/工具脚本更友好）。"""
    global _client
    if _client is None:
        _client = LLMClient(get_settings())
    return _client


class AgentState(TypedDict):
    messages: list
    iteration: int
    verification: NotRequired[dict]
    persist_result: NotRequired[str]


# ---------------- 内部工具函数 ----------------
def _last_action(state: AgentState) -> AgentAction | None:
    """解析最后一条 assistant 消息；不是结构化决策时返回 None。"""
    last = state["messages"][-1]
    if last.get("role") != "assistant":
        return None
    try:
        return AgentAction.model_validate(json.loads(_extract_json_object(last["content"])))
    except (json.JSONDecodeError, ValidationError):
        return None


def _container_name(state: AgentState, payload: FinishPayload) -> str:
    """定位要验证的容器：优先 finish 声明，其次历史工具调用，最后默认 mysql。"""
    if payload.container_name:
        return payload.container_name
    for message in reversed(state["messages"]):
        if message.get("role") != "assistant":
            continue
        try:
            past = AgentAction.model_validate(
                json.loads(_extract_json_object(message["content"]))
            )
        except (json.JSONDecodeError, ValidationError):
            continue
        name = past.action_input.get("container_name")
        if name:
            return name
    return "mysql"


# ---------------- 节点 ----------------
def node_agent(state: AgentState) -> dict:
    """LLM 决策；finish 时提前校验结构化字段，不合规就喂回重来。"""
    try:
        action = _get_client().agent_thought(state["messages"])
    except LLMError as exc:
        return {
            "messages": state["messages"]
            + [{"role": "user", "content": f"[系统提示] 输出无效: {exc}，请重新决策"}],
            "iteration": state["iteration"] + 1,
        }

    if action.action == FINISH_ACTION:
        try:
            FinishPayload.model_validate(action.action_input)
        except ValidationError as exc:
            first = exc.errors()[0]
            return {
                "messages": state["messages"]
                + [
                    {
                        "role": "user",
                        "content": (
                            f"[系统提示] finish 参数不合规: {first['loc']} {first['msg']}。"
                            "请补齐 success/root_cause/solution/evidence 后重新提交。"
                        ),
                    }
                ],
                "iteration": state["iteration"] + 1,
            }

    return {
        "messages": state["messages"]
        + [{"role": "assistant", "content": action.model_dump_json()}],
        "iteration": state["iteration"] + 1,
    }


def route_after_agent(state: AgentState) -> str:
    """先判断 finish（即使刚好到迭代上限，也要给它验证的机会），再判断上限。"""
    action = _last_action(state)
    if action is not None and action.action == FINISH_ACTION:
        return "verify"
    if state["iteration"] >= MAX_ITERATIONS:
        return "end"
    return "tools" if action is not None else "agent"


def node_tools(state: AgentState) -> dict:
    action = _last_action(state)
    if action is None:
        return {"messages": state["messages"] + [{"role": "user", "content": "[系统提示] 无法解析动作"}]}
    observation = registry.execute(action.action, action.action_input)
    return {
        "messages": state["messages"] + [{"role": "user", "content": f"[工具观察] {observation}"}]
    }


def node_verify(state: AgentState) -> dict:
    """事实核查：Agent 说成功不算数，代码查到的状态才算数。"""
    action = _last_action(state)
    if action is None:
        return {"verification": {"passed": False, "reason": "unparseable_finish"}}
    payload = FinishPayload.model_validate(action.action_input)

    if not payload.success:
        # Agent 自认失败：不验证、不沉淀
        return {
            "verification": {
                "passed": False,
                "reason": "agent_reported_failure",
                "evidence": payload.evidence,
            }
        }

    container = _container_name(state, payload)
    passed, evidence = container_is_running(container)
    if passed:
        return {"verification": {"passed": True, "evidence": evidence, "container": container}}

    # 核查失败：把事实作为观察喂回，让 Agent 继续处理
    return {
        "messages": state["messages"]
        + [
            {
                "role": "user",
                "content": f"[验证失败] {evidence}。success=true 缺少事实依据，请继续处理。",
            }
        ],
        "verification": {"passed": False, "reason": "fact_check_failed", "evidence": evidence},
        "iteration": state["iteration"] + 1,
    }


def route_after_verify(state: AgentState) -> str:
    verification = state.get("verification", {})
    if verification.get("passed"):
        return "persist"
    if verification.get("reason") == "fact_check_failed" and state["iteration"] < MAX_ITERATIONS:
        return "agent"
    return "end"


def node_persist(state: AgentState, case_writer: CaseWriter | None = None) -> dict:
    """把验证通过的修复沉淀为案例；未配置记忆时直接跳过。"""
    if case_writer is None:
        logger.debug("未配置 CaseWriter，跳过自动沉淀")
        return {"persist_result": "disabled"}

    action = _last_action(state)
    if action is None:
        return {"persist_result": "failed"}
    payload = FinishPayload.model_validate(action.action_input)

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
            {"role": "system", "content": build_agent_system_prompt()},
            {"role": "user", "content": problem},
        ],
        "iteration": 0,
    }
