"""工具层：Agent 的手和脚（V4.0，原生 Function Calling）。

设计要点：
- Schema 自动生成：普通工具从类型注解推导，finish 用 Pydantic 模型；
- Docker 客户端**懒加载**：import 本模块不应要求 Docker 正在运行；
- 所有工具**不抛异常**，失败返回文本，作为 tool 消息喂回模型；
- 会产生副作用的工具配验证器（container_is_running）。
"""
import docker
from docker.errors import APIError, NotFound

from .contracts import FinishPayload
from .tool_registry import ToolRegistry

registry = ToolRegistry()

_client = None


def _get_client():
    """懒加载 Docker 客户端：只有真正调用工具时才连接 daemon。"""
    global _client
    if _client is None:
        _client = docker.from_env()
    return _client


@registry.register(
    name="restart_container",
    description="重启指定的 Docker 容器。适用于容器崩溃、无响应、连接被拒绝等环境类故障。",
    parameters={"container_name": "容器名称，例如 mysql"},
    writable=True,
)
def restart_container(container_name: str) -> str:
    try:
        container = _get_client().containers.get(container_name)
        container.restart()
        container.reload()
    except NotFound:
        return f"失败: 容器 {container_name} 不存在"
    except APIError as exc:
        return f"失败: {exc}"
    return f"容器 {container_name} 已重启，当前状态: {container.status}"


@registry.register(
    name="get_container_logs",
    description="获取容器最近的日志。用于排查故障原因，或重启后确认启动是否正常。",
    parameters={
        "container_name": "容器名称，例如 mysql",
        "tail": "返回最近多少行，默认 50",
    },
)
def get_container_logs(container_name: str, tail: int = 50) -> str:
    try:
        logs = _get_client().containers.get(container_name).logs(tail=tail)
    except NotFound:
        return f"失败: 容器 {container_name} 不存在"
    except APIError as exc:
        return f"失败: {exc}"
    # logs() 返回 bytes，必须解码；截断防止撑爆上下文（V1 的同款思维）
    return logs.decode("utf-8", errors="replace")[-2000:]


@registry.register(
    name="get_container_status",
    description="查询容器当前状态（running/exited 等）。修复后用它确认是否真的恢复。",
    parameters={"container_name": "容器名称，例如 mysql"},
)
def get_container_status(container_name: str) -> str:
    try:
        container = _get_client().containers.get(container_name)
        container.reload()
    except NotFound:
        return f"失败: 容器 {container_name} 不存在"
    except APIError as exc:
        return f"失败: {exc}"
    return f"容器 {container_name} 当前状态: {container.status}"


@registry.register(
    name="finish",
    description="结束任务并提交结构化结论。只有观察到修复成功的证据时 success 才能为 true。",
    schema_model=FinishPayload,
)
def finish(
    success: bool,
    root_cause: str = "",
    solution: str = "",
    evidence: str = "",
    category: str = "未知",
    container_name: str | None = None,
    suggestions: list[str] | None = None,
) -> str:
    """finish 的"执行"只是形式上的；真正的处理在图的 verify/persist 节点。"""
    return "任务结束"


def container_is_running(container_name: str) -> tuple[bool, str]:
    """验证器：代码层的"事实核查"，不依赖 LLM 自述。

    与 restart_container 配对：会重启容器的工具，其验证方式就是查容器状态。
    返回 (是否通过, 证据文本)。
    """
    try:
        container = _get_client().containers.get(container_name)
        container.reload()
    except NotFound:
        return False, f"容器 {container_name} 不存在"
    except APIError as exc:
        return False, f"查询容器状态失败: {exc}"
    passed = container.status == "running"
    return passed, f"容器 {container_name} 当前状态={container.status}"
