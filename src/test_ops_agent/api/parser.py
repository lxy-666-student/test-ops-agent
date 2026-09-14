"""JUnit XML 解析器：从 pytest --junitxml 产物中提取失败用例。

V2.0 的核心能力升级（面试亮点）：
V1.0 是把整份日志"全文甩给 LLM"；
V2.0 是先**结构化解析**，只把"失败用例 + 错误信息 + 堆栈"喂给 LLM——
信息密度更高、token 更省，而且解析结果是强类型数据（FailureCase），
下游（V3.0 的工具选择）可以直接按字段判断。

选型依据见 ADR-002：xml.etree.ElementTree 是标准库，零依赖。
"""
import xml.etree.ElementTree as ET

from .schemas import FailureCase


def parse_failures(xml_text: str) -> list[FailureCase]:
    """解析 JUnit XML，返回所有失败用例；解析失败直接抛 ET.ParseError（fail-fast）。"""
    root = ET.fromstring(xml_text)
    failures: list[FailureCase] = []
    for case in root.iter("testcase"):
        failure = case.find("failure")
        if failure is None:
            continue  # 通过的用例没有 <failure> 子节点
        failures.append(
            FailureCase(
                test_class=case.get("classname", "未知类"),
                test_name=case.get("name", "未知用例"),
                error_message=(failure.get("message") or "").strip(),
                stack_trace=(failure.text or "").strip(),
            )
        )
    return failures


def failures_to_text(failures: list[FailureCase]) -> str:
    """把结构化失败用例拼成一段适合 LLM 阅读的报告文本。"""
    blocks = []
    for i, case in enumerate(failures, start=1):
        blocks.append(
            f"[失败用例 {i}] {case.test_class}::{case.test_name}\n"
            f"错误信息: {case.error_message}\n"
            f"堆栈:\n{case.stack_trace}"
        )
    return "\n\n".join(blocks)
