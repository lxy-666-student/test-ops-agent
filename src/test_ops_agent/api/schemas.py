"""API 层数据契约：HTTP 接口的请求/响应 Schema（V2.0 新增）。

与 V1 的 models.py 分工（面试可讲）：
- models.py 定义**领域模型**（DiagnosisResult）——描述业务本身，被全项目复用；
- schemas.py 定义**接口模型**（FailureCase/DiagnoseResponse）——描述"这个 HTTP 接口长什么样"。

两者分离的原因：接口层会随前端需求随意演进（加字段、改结构），
但领域模型必须稳定——把两层混在一起，接口演进会污染业务逻辑。
"""
from typing import Literal

from pydantic import BaseModel, Field

from ..models import DiagnosisResult


class FailureCase(BaseModel):
    """从 JUnit XML 中提取出的一个失败用例。"""

    test_class: str = Field(..., description="用例所属类（JUnit 的 classname 属性）")
    test_name: str = Field(..., description="用例名")
    error_message: str = Field(default="", description="失败信息（failure 的 message 属性）")
    stack_trace: str = Field(default="", description="错误堆栈")


class ReferenceItem(BaseModel):
    """本次诊断参考过的历史案例（供前端展示"记忆命中了什么"）。"""

    error_signature: str
    root_cause: str
    solution: str
    similarity: float = Field(..., ge=-1.0, le=1.0)


class DiagnoseResponse(BaseModel):
    """POST /diagnose 的响应结构。"""

    status: Literal["ok", "error"]
    message: str | None = Field(default=None, description="附加说明（如'没有失败用例'）")
    failed_case_count: int = Field(..., description="失败用例数量")
    failures: list[FailureCase] = Field(..., description="失败用例明细")
    diagnosis: DiagnosisResult | None = Field(
        default=None, description="LLM 诊断结果；无失败用例时为 None"
    )
    processing_time_ms: float | None = Field(
        default=None, description="LLM 诊断耗时（毫秒），可观测性指标"
    )
    model: str | None = Field(default=None, description="本次使用的 LLM 模型")
    references: list[ReferenceItem] = Field(
        default_factory=list, description="本次诊断参考的历史案例（记忆为空时为空列表）"
    )
