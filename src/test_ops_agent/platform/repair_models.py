"""修复层数据契约（V4.6）。

设计原则：
- 五类消息各自独立（SystemPrompt / UserQuestion / AssistantReply / ToolResult / ErrorFeedback），
  用 type 作为判别字段组成联合类型；
- AI 只返回 AssistantReply，其余四类由我们自己构造；
- 修复结果明确区分"Agent 声称成功"和"平台验证通过"。
"""
from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, model_validator

Fixability = Literal["fixable", "likely_unfixable", "unknown"]
RepairStatus = Literal[
    "not_attempted",
    "running",
    "repaired",
    "verification_failed",
    "repair_failed",
    "unfixable",
]


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict = Field(default_factory=dict)


class SystemPrompt(BaseModel):
    type: Literal["system_prompt"] = "system_prompt"
    content: str


class UserQuestion(BaseModel):
    type: Literal["user_question"] = "user_question"
    content: str


class AssistantReply(BaseModel):
    type: Literal["assistant_reply"] = "assistant_reply"
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)


class ToolResult(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    tool_call_id: str
    name: str
    content: str


class ErrorFeedback(BaseModel):
    type: Literal["error_feedback"] = "error_feedback"
    content: str
    source: Literal["runtime", "validation", "verification"] = "runtime"


AgentMessage = Annotated[
    Union[SystemPrompt, UserQuestion, AssistantReply, ToolResult, ErrorFeedback],
    Field(discriminator="type"),
]


class RepairOutcome(BaseModel):
    claimed_success: bool
    root_cause: str = ""
    solution: str = ""
    evidence: str = ""
    suggestions: list[str] = Field(default_factory=list)


class AgentRound(BaseModel):
    round_id: str
    messages: list[AgentMessage] = Field(default_factory=list)
    outcome: RepairOutcome | None = None
    exception: str | None = None
    started_at: datetime
    finished_at: datetime | None = None

    @property
    def system_prompt(self) -> SystemPrompt | None:
        return next((m for m in self.messages if isinstance(m, SystemPrompt)), None)

    @property
    def user_question(self) -> UserQuestion | None:
        return next((m for m in self.messages if isinstance(m, UserQuestion)), None)


class GraphRunResult(BaseModel):
    """一次修复图执行的产物（供 RepairService 组装 RepairResult）。"""

    agent_round: AgentRound
    status: RepairStatus
    verification_passed: bool | None = None
    verification_message: str = ""
    persist_result: str = ""


class FailedCaseDetail(BaseModel):
    """一条失败用例的摘要（发给 UI / 用于分组）。"""

    case_id: str
    name: str
    request_line: str
    expected: str
    actual: str
    error_type: str
    response_snippet: str
    status: RepairStatus = "not_attempted"


class FailureGroup(BaseModel):
    """同一类失败的一组用例。"""

    group_id: str
    error_type: str
    fixability: Fixability
    fixability_reason: str
    cases: list[FailedCaseDetail] = Field(default_factory=list)


class RepairRequest(BaseModel):
    """UI → 修复服务。"""

    run_id: str
    group_ids: list[str] = Field(default_factory=list)
    case_ids: list[str] = Field(default_factory=list)
    env_hint: str = ""
    max_attempts: int = 2


class RepairResult(BaseModel):
    """修复服务 → UI。"""

    group_id: str
    case_ids: list[str]
    status: RepairStatus
    fixability: Fixability
    fixability_reason: str

    outcome: RepairOutcome | None = None
    verification_passed: bool | None = None
    verification_message: str = ""
    attempts: int = 1
    message: str = ""
    agent_round: AgentRound | None = None
