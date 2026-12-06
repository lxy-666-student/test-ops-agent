"""平台 API 的请求/响应契约（V4.8）。"""
from typing import Literal

from pydantic import BaseModel, Field

from ..platform.result import RunResult


class CreateSessionRequest(BaseModel):
    title: str = "新会话"
    project_root: str | None = None
    test_tool: str | None = "pytest"
    test_args: list[str] = Field(default_factory=list)


class CodeRepairRequest(BaseModel):
    project_root: str
    message: str | None = None
    tool: Literal["pytest", "mvn", "gradle", "cmake", "make"] = "pytest"
    test_args: list[str] = Field(default_factory=list)
    no_write: bool = False


class TaskResponse(BaseModel):
    task_id: str
    status: str = "pending"


class RunCasesRequest(BaseModel):
    cases_path: str
    base_url: str | None = None


class RunCasesResponse(BaseModel):
    run_id: str
    result: RunResult


class RepairRunRequest(BaseModel):
    run_id: str
    group_ids: list[str] = Field(default_factory=list)
    case_ids: list[str] = Field(default_factory=list)
    env_hint: str = ""


class RunPytestRequest(BaseModel):
    project_path: str
    args: list[str] = Field(default_factory=list)
