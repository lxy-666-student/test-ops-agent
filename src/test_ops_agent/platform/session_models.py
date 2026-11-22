"""会话数据契约（V4.7）。

设计要点：
- 完整会话存给人看（回放/审计），模型只看摘要 + 最近 N 轮 + 结构化事实；
- SessionContext 保存不会被摘要丢掉的关键信息（项目路径、测试命令、改动文件）。
"""
from datetime import datetime

from pydantic import BaseModel, Field

from .repair_models import AgentRound


class SessionContext(BaseModel):
    """会话的结构化事实（给模型用的"工作记忆"）。"""

    project_root: str | None = None
    test_tool: str | None = None
    test_args: list[str] = Field(default_factory=list)
    changed_files: list[str] = Field(default_factory=list)
    last_failure: str = ""
    open_issues: list[str] = Field(default_factory=list)

    def to_prompt(self) -> str:
        lines = []
        if self.project_root:
            lines.append(f"项目根目录: {self.project_root}")
        if self.test_tool:
            args = " ".join(self.test_args) if self.test_args else ""
            lines.append(f"测试命令: {self.test_tool} {args}".strip())
        if self.changed_files:
            lines.append("已修改文件: " + ", ".join(self.changed_files[:10]))
        if self.last_failure:
            lines.append(f"最近失败: {self.last_failure[:300]}")
        if self.open_issues:
            lines.append("未解决: " + "; ".join(self.open_issues[:5]))
        return "\n".join(lines)


class Session(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime

    rounds: list[AgentRound] = Field(default_factory=list)
    summary: str = ""
    context: SessionContext = Field(default_factory=SessionContext)
    max_context_chars: int = 8000


class SessionSummary(BaseModel):
    """会话列表用的轻量视图。"""

    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    round_count: int
    project_root: str | None = None
