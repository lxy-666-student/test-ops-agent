"""Agent 数据契约（V4.0）。

- AgentAction：每一轮决策的输出，action 的合法值由工具注册表派生（单一事实来源）；
- FinishPayload：finish 时提交的结构化结论，沉淀案例就靠它。
"""
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .tools import registry  # 导入即完成工具注册（注册表是唯一事实来源）

FINISH_ACTION = "finish"


class AgentAction(BaseModel):
    """LLM 每一轮的决策。"""

    thought: str = Field(..., description="思考过程")
    action: str = Field(..., description="工具名或 finish")
    action_input: dict = Field(default_factory=dict, description="工具参数")

    @field_validator("action")
    @classmethod
    def _validate_action(cls, value: str) -> str:
        # 合法动作 = 注册表里的工具 + 控制动作 finish
        allowed = {*registry.names(), FINISH_ACTION}
        if value not in allowed:
            raise ValueError(f"action 必须是 {sorted(allowed)} 之一")
        return value


class FinishPayload(BaseModel):
    """finish 时提交的结论（收敛成一个可入库的案例）。"""

    success: bool = Field(..., description="本次修复是否成功")
    root_cause: str = Field(default="", description="根因（一句话）")
    solution: str = Field(default="", description="实际执行的修复动作")
    evidence: str = Field(default="", description="观察到的验证证据")
    category: Literal["环境问题", "代码回归", "配置错误", "未知"] = "未知"
    container_name: str | None = Field(default=None, description="涉及的容器名")

    @model_validator(mode="after")
    def _require_fields_on_success(self) -> "FinishPayload":
        if self.success:
            for field_name in ("root_cause", "solution", "evidence"):
                if not getattr(self, field_name).strip():
                    raise ValueError(f"success=true 时 {field_name} 不能为空")
        return self
