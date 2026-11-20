from typing import Literal

from pydantic import BaseModel, Field


class CaseResult(BaseModel):
    """一条用例的执行结果。"""
    case_id: str
    name: str
    passed: bool

    status_code: int | None = None
    elapsed_ms: float = 0.0
    request_line: str = ""
    response_snippet: str = ""

    # none / connection / timeout / assertion / exception
    error_type: Literal["none" , "connection" , "timeout",  "assertion" , "exception"] ="none"
    error_message: str = ""
    failed_checks: list[str] = Field(default_factory=list)


class RunResult(BaseModel):
    """一次批量执行的结果。"""
    results: list[CaseResult]

    @property
    def ok(self) -> bool:
        return all(item.passed for item in self.results)

    def summary(self) -> str:
        passed = sum(1 for item in self.results if item.passed)
        return f"{passed}/{len(self.results)} 条用例通过"