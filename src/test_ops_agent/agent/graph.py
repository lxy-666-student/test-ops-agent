import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..config import get_settings
from ..llm import LLMClient, LLMError, _extract_json_object
from ..prompts import SYSTEM_AGENT_PROMPT
from .agentaction import AgentAction
from .tools import ACTION_DICT

class AgentState(TypedDict):
    messages: list
    iteration: int

client=LLMClient(get_settings())
def node_agent(state:AgentState)->dict:
    messages=state["messages"]
    try:
      raw=client.agent_thought(messages)
    except LLMError as e:
      return {"messages": state["messages"]+[{"role": "user", "content": f"[系统提示] 输出无效: {e}"}],
              "iteration":state["iteration"] + 1}
    return { "messages": state["messages"] + [{"role": "assistant", "content": raw.model_dump_json()}],"iteration":state["iteration"]+1}

def route_after_agent(state:AgentState)->str:
    if state["iteration"]>=5:
        return "end"
    messages=state["messages"]
    agent_result=messages[-1]
    if agent_result["role"]!="assistant":
        return "agent"
    action=AgentAction.model_validate(json.loads(_extract_json_object(agent_result["content"])))
    if action.action=="finish":
        return "end"

    return "tools"

def node_tools(state:AgentState)->dict:
    messages=state["messages"]
    agent_result=messages[-1]
    agent_action=AgentAction.model_validate(json.loads(_extract_json_object(agent_result["content"])))
    if agent_action.action not in ACTION_DICT:
        ob=f"未知动作 {agent_action.action}，可选: {list(ACTION_DICT)}"
    else:
        fn=ACTION_DICT[agent_action.action]
        ob=fn(**agent_action.action_input)

    return {"messages": messages+[{"role":"user","content":f"[工具观察]{ob}"}]}

def build_graph():
    graph=StateGraph(AgentState)
    graph.add_node("agent",node_agent)
    graph.add_node("tools",node_tools)
    graph.add_edge(START,"agent")
    graph.add_conditional_edges("agent",route_after_agent,{"tools":"tools","agent":"agent","end":END})
    graph.add_edge("tools","agent")
    return graph.compile()



