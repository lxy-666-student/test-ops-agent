"""修复评估：纯规则函数，不调用 LLM。

为什么用规则而不是让 Agent 自评：
- Agent 只有 Docker 工具，改不了代码/配置；
- 让 LLM 判断"能不能修"会过度自信，白烧 token；
- 规则先判，Agent 只能在可修范围内尝试。
"""
from .repair_models import Fixability


def assess_failure(error_type: str, status_code: int | None = None) -> tuple[Fixability, str]:
    """根据失败类型给出修复评估。返回 (评估, 原因)。"""
    if error_type == "connection":
        return "fixable", "连接失败通常是服务/容器未运行"

    if error_type == "timeout":
        return "fixable", "超时通常是负载或网络问题"

    if error_type == "assertion":
        if status_code is not None and status_code >= 500:
            return "unknown", "5xx 可能是依赖服务故障，可尝试修复"
        if status_code is not None and 400 <= status_code < 500:
            return "likely_unfixable", "4xx 通常是路径/参数/权限问题，需要改代码或配置"
        return "likely_unfixable", "响应内容不符通常是业务逻辑变化，需要改代码"

    if error_type == "exception":
        return "unknown", "未知异常，可尝试一次，失败后建议人工介入"

    return "unknown", "未知失败类型"
