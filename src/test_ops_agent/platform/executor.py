"""执行一条用例并断言。异常必须被隔离成 CaseResult，不能让整批崩掉。"""
import time

import httpx

from .case_loader import render
from .model import TestCase
from .result import CaseResult


def _full_url(base_url: str, path: str) -> str:
    """拼接 base_url 与相对路径，避免出现双斜杠或漏斜杠。"""
    return base_url.rstrip("/") + "/" + path.lstrip("/")


def _is_subset(expected, actual) -> bool:
    """expected 是 actual 的子集：只检查写出来的字段，允许响应多字段。"""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(
            key in actual and _is_subset(value, actual[key])
            for key, value in expected.items()
        )
    return expected == actual


def execute_case(case: TestCase, env: dict[str, str]) -> CaseResult:
    # 1. 变量替换（{{base_url}} 等），再重新校验一次
    data = render(case.model_dump(by_alias=True), env)
    case = TestCase.model_validate(data)

    base_url = env.get("base_url")
    if not base_url:
        return CaseResult(
            case_id=case.id,
            name=case.name,
            passed=False,
            error_type="exception",
            error_message="环境变量缺少 base_url",
        )

    url = _full_url(base_url, case.request.url)
    request_line = f"{case.request.method} {case.request.url}"

    # 先建一张"失败"的卡片；成功时再改成 passed=True，保证任何分支都有完整信息
    result = CaseResult(case_id=case.id, name=case.name, passed=False, request_line=request_line)

    # 2. 发请求 + 计时
    started = time.perf_counter()
    try:
        with httpx.Client() as client:
            response = client.request(
                case.request.method,
                url,
                params=case.request.params,
                headers=case.request.headers,
                json=case.request.body,
                timeout=case.request.timeout_s,
            )
    except httpx.ConnectError as exc:
        result.error_type = "connection"
        result.error_message = f"连接失败: {exc}"
        return result
    except httpx.TimeoutException as exc:
        result.error_type = "timeout"
        result.error_message = f"请求超时: {exc}"
        return result
    except Exception as exc:  # noqa: BLE001 —— 单条用例异常不能拖垮整批
        result.error_type = "exception"
        result.error_message = f"请求异常: {exc}"
        return result
    finally:
        result.elapsed_ms = round((time.perf_counter() - started) * 1000, 1)

    # 3. 填写响应信息（注意是 response.text，不是 response[:500]）
    result.status_code = response.status_code
    result.response_snippet = response.text[:500]

    # 4. 断言（收集全部失败，而不是遇到第一个就返回）
    checks: list[str] = []

    if response.status_code != case.expect.status:
        checks.append(f"状态码：期望 {case.expect.status}，实际 {response.status_code}")

    if case.expect.json_body is not None:
        try:
            actual_json = response.json()
        except ValueError:
            checks.append("JSON：响应不是合法 JSON")
        else:
            if not _is_subset(case.expect.json_body, actual_json):
                checks.append(f"JSON：期望包含 {case.expect.json_body}，实际 {actual_json}")

    if case.expect.max_time_ms is not None and result.elapsed_ms > case.expect.max_time_ms:
        checks.append(f"耗时：期望 ≤ {case.expect.max_time_ms}ms，实际 {result.elapsed_ms}ms")

    if checks:
        result.error_type = "assertion"
        result.error_message = "断言失败"
        result.failed_checks = checks
    else:
        result.passed = True

    return result
