"""V2.0 单元测试：验证 JUnit XML 解析器。

这是项目第一批"给自己的代码写的测试"——之前 tests/ 里只有故障注入演示用例。
两者现在分离管理：本目录（tests/）要求永远全绿，故障注入在 tests/fault_injection/。
"""
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from src.test_ops_agent.api.parser import failures_to_text, parse_failures

FIXTURE = Path(__file__).parent / "fixtures" / "sample_junit.xml"


def test_parse_extracts_failed_cases():
    """核心场景：2 个用例 1 过 1 挂，解析出 1 个失败用例且字段完整。"""
    failures = parse_failures(FIXTURE.read_text(encoding="utf-8"))
    assert len(failures) == 1
    case = failures[0]
    assert case.test_class == "tests.test_calc"
    assert case.test_name == "test_divide_by_zero"
    assert "division by zero" in case.error_message
    assert "ZeroDivisionError" in case.stack_trace


def test_parse_returns_empty_when_all_pass():
    """边界场景：报告全绿 → 返回空列表，不报错。"""
    xml_text = '<testsuites><testsuite tests="1"><testcase classname="a" name="b"/></testsuite></testsuites>'
    assert parse_failures(xml_text) == []


def test_parse_rejects_invalid_xml():
    """异常场景：非法 XML → 抛 ET.ParseError（fail-fast，由路由层转成 400）。"""
    with pytest.raises(ET.ParseError):
        parse_failures("这不是 XML")


def test_failures_to_text_contains_key_info():
    """文本组装：LLM 能看到的关键信息（用例名/错误/堆栈）都要在。"""
    failures = parse_failures(FIXTURE.read_text(encoding="utf-8"))
    text = failures_to_text(failures)
    assert "test_divide_by_zero" in text
    assert "division by zero" in text
    assert "ZeroDivisionError" in text
