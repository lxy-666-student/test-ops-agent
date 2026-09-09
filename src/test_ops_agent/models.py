"""数据契约（Data Contract）：跨模块传递的数据一律用 Pydantic 模型定义。

为什么不用 dict 裸传？LLM 返回的是不可信的自然语言，
Schema 强校验是把它接入工程系统的第一道闸门：
校验不过就快速失败（fail-fast），而不是让垃圾数据往下游流。
"""
from typing import Literal

from pydantic import BaseModel, Field


class DiagnosisResult(BaseModel):
    """LLM 诊断结果的标准结构。"""

    category: Literal["环境问题", "代码回归", "配置错误", "未知"] = Field(
        ..., description="故障类别。这个字段在 V3.0 将直接决定 Agent 选择哪个工具"
    )
    root_cause: str = Field(..., description="根因分析，一句话说清楚")
    fix_suggestions: list[str] = Field(
        default_factory=list, description="修复建议，按优先级排序"
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="诊断置信度，0~1")
    affected_code_hint: str | None = Field(
        default=None, description="可能出错的代码位置提示（可为空）"
    )
