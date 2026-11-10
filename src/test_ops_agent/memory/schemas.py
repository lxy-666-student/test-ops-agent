"""记忆层数据契约（V4.0）。

沿用 ADR-000 铁律：跨模块数据一律 Pydantic 模型，禁止裸 dict。
好处：入库前就把"缺字段 / 类型错 / 枚举值非法"挡住，而不是等数据库报错。
"""
from typing import Literal

from pydantic import BaseModel, Field


class FailureCaseCreate(BaseModel):
    """一条待入库的故障案例。"""

    error_signature: str = Field(..., min_length=1, description="原始错误特征（检索锚点）")
    category: Literal["环境问题", "代码回归", "配置错误", "未知"]
    root_cause: str = Field(..., min_length=1, description="根因")
    solution: str = Field(..., min_length=1, description="实际执行的解决方案")
    outcome: Literal["success", "failed"] = Field(
        default="success", description="执行结果：决定这条案例是否值得被检索到"
    )
    source: Literal["manual", "auto"] = Field(
        default="manual", description="案例来源：人工整理 / Agent 自动沉淀"
    )


class FailureCaseHit(FailureCaseCreate):
    """检索结果：案例 + 相似度。"""

    id: int
    similarity: float = Field(..., ge=-1.0, le=1.0, description="余弦相似度，越接近 1 越相似")

