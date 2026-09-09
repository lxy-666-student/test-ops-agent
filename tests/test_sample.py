"""V1.0 的示例测试套件：故意包含一个必挂的用例。

这不是 bug，是"原料"——V1.0 的日志分析助手需要一份真实的报错日志。
V3.0 之后，这份"原料"会演变成故障注入（fault injection）实验的一部分。
"""


def test_addition_passes():
    """对照组：一个正常通过的用例。"""
    assert 1 + 1 == 2


def test_division_by_zero_fails():
    """故意的除零错误：制造一个"代码回归"类故障。"""
    result = 1 / 0  # 这里必挂：ZeroDivisionError
    assert result == 0
