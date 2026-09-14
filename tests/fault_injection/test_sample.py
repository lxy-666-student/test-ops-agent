"""故障注入演示套件：故意包含一个必挂的用例。

这不是 bug，是"原料"——给 V1.0 的日志分析助手 / V2.0 的诊断服务制造真实报错。
它被单独放在 fault_injection/ 目录，与 tests/ 下的真实单元测试隔离：
CI 只跑 tests/（必须全绿），fault_injection/ 只在演示时手动跑。
"""


def test_addition_passes():
    """对照组：一个正常通过的用例。"""
    assert 1 + 1 == 2


def test_division_by_zero_fails():
    """故意的除零错误：制造一个"代码回归"类故障。"""
    result = 1 / 0  # 这里必挂：ZeroDivisionError
    assert result == 0
