"""Agent 的结构化产出契约（与工具/注册表解耦，避免循环导入）。"""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class FinishPayload(BaseModel):
    """finish 工具的参数 Schema（同时用于 Function Calling 的 JSON Schema）。"""

    success: bool = Field(..., description="本次修复是否成功")
    root_cause: str = Field(default="", description="根因，一句话")
    solution: str = Field(default="", description="实际执行的修复动作")
    evidence: str = Field(default="", description="观察到的验证证据")
    category: Literal["环境问题", "代码回归", "配置错误", "未知"] = Field(
        default="未知", description="故障类别"
    )
    container_name: str | None = Field(default=None, description="涉及的容器名")
    suggestions: list[str] = Field(default_factory=list, description="后续建议")

    @model_validator(mode="after")
    def _require_fields_on_success(self) -> "FinishPayload":
        if self.success:
            for field_name in ("root_cause", "solution", "evidence"):
                if not getattr(self, field_name).strip():
                    raise ValueError(f"success=true 时 {field_name} 不能为空")
        return self
