"""可选的 LangSmith 追踪。

只有 `LANGSMITH_TRACING=true` 时才包裹函数；否则原样返回，零开销。
LangFuse 未接入，可在后续用 callback 替换。
"""
import os
from collections.abc import Callable

from loguru import logger


def traceable(name: str, run_type: str = "chain") -> Callable:
    def decorator(fn: Callable) -> Callable:
        if os.getenv("LANGSMITH_TRACING", "").lower() != "true":
            return fn
        try:
            from langsmith import traceable as ls_traceable
        except ImportError:
            logger.warning("LANGSMITH_TRACING=true 但未安装 langsmith，跳过追踪")
            return fn
        return ls_traceable(name=name, run_type=run_type)(fn)

    return decorator
