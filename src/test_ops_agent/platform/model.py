"""用例的 Pydantic 契约：加载时就把非法 YAML 挡住。"""
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RequestSpec(BaseModel):
    # 允许用字段名或别名两种写法传值（YAML 里仍写 json，避免和 BaseModel.json 冲突）
    model_config = ConfigDict(populate_by_name=True)

    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"]
    url: str = Field(..., min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = Field(default=None, alias="json")
    timeout_s: float = Field(default=10.0, gt=0)

    @field_validator("method", mode="before")
    @classmethod
    def _upper_method(cls, value: Any) -> Any:
        # mode="before"：先转大写，再交给 Literal 校验
        return value.upper() if isinstance(value, str) else value


class ExpectSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    status: int = Field(..., ge=100, le=599)
    json_body: dict[str, Any] | None = Field(default=None, alias="json")
    max_time_ms: float | None = None


class TestCase(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    request: RequestSpec
    expect: ExpectSpec

    @field_validator("id")
    @classmethod
    def _valid_id(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
            raise ValueError("id 只能包含字母、数字、下划线、连字符")
        return value


class CaseFile(BaseModel):
    version: int = 1
    environment: dict[str, str] = Field(default_factory=dict)
    cases: list[TestCase]

    @model_validator(mode="after")
    def _unique_ids(self) -> "CaseFile":
        seen: set[str] = set()
        for case in self.cases:
            if case.id in seen:
                raise ValueError(f"重复的用例 id: {case.id}")
            seen.add(case.id)
        return self
