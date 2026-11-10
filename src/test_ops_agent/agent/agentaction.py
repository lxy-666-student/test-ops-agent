"""Agent 数据契约。

- AgentAction：手写 ReAct 教学版本（reactloop.py）使用的 JSON 动作协议；
- FinishPayload：结构化结论，生产路径（graph.py）通过原生 Function Calling 产生。

生产路径已改为原生 Function Calling，不再使用 AgentAction 解析字符串。
"""
from pydantic import BaseModel, Field, field_validator

from .contracts import FinishPayload  # noqa: F401 —— 对外保持同一导出位置
from .tools import registry  # 导入即完成工具注册（注册表是唯一事实来源）

FINISH_ACTION = "finish"


class AgentAction(BaseModel):
    """手写 ReAct 循环的决策结构（教学版本保留）。"""

    thought: str = Field(..., description="思考过程")
    action: str = Field(..., description="工具名或 finish")
    action_input: dict = Field(default_factory=dict, description="工具参数")

    @field_validator("action")
    @classmethod
    def _validate_action(cls, value: str) -> str:
        allowed = {*registry.names(), FINISH_ACTION}
        if value not in allowed:
            raise ValueError(f"action 必须是 {sorted(allowed)} 之一")
        return value
