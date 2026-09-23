def restart_container(container_name: str) -> str:
    """重启指定的 Docker 容器。

    作用：当容器崩溃、无响应或需要重新启动来恢复服务时使用。

    Args:
        container_name: 要重启的容器名称，例如 "mysql"。

    Returns:
        描述重启结果的字符串，例如 "[模拟] 容器 mysql 已重启，状态: running"。
    """
    return f"[模拟] 容器 {container_name} 已重启，状态: running"


def get_container_logs(container_name: str, tail: int = 50) -> str:
    """获取指定容器最近的日志。

    作用：查看容器运行状态、定位错误原因。通常在重启前先查看日志，
    重启后再次查看以确认恢复情况。

    Args:
        container_name: 容器名称，例如 "mysql"。
        tail: 返回最近多少行日志，默认 50。

    Returns:
        包含最近日志内容的字符串，例如 "[模拟] 容器 mysql 最近 50 行日志：一切正常"。
    """
    return f"[模拟] 容器 {container_name} 最近 {tail} 行日志：一切正常"


def finish() -> str:
    """表示任务结束，不再执行任何工具。

    作用：当问题已解决，或已得出最终结论，不需要再调用其他工具时使用。

    Returns:
        固定字符串 "任务结束"。
    """
    return "任务结束"


ACTION_DICT = {
    "restart_container": restart_container,
    "get_container_logs": get_container_logs,
    "finish": finish,
}