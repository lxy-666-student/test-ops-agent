"""工具注册表（V4.0）：工具定义的唯一事实来源。

解决三个真实痛点：
1. 工具说明只写一次 —— prompt 里的工具清单由注册表自动生成，不再手抄；
2. 可用动作只定义一次 —— AgentAction 的合法性校验直接问注册表；
3. 执行入口统一 —— 未知工具/参数错误都转成文本返回，绝不抛异常打断 Agent 循环。

设计边界：这不是插件框架，只是 50 行的注册表。工具定义仍然写在 tools.py 里。
"""
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ToolInfo:
    """一个工具的元信息 + 实现。"""

    name: str
    description: str
    parameters: dict[str, str]
    func: Callable[..., str]
    writable: bool = field(default=False)  # 是否会产生副作用（用于安全审查/文档）

    def render(self) -> str:
        """渲染成 prompt 里的一段工具说明。"""
        if self.parameters:
            params = "\n".join(f"     - {k}: {v}" for k, v in self.parameters.items())
        else:
            params = "     无"
        return f"{self.name}\n   作用：{self.description}\n   参数：\n{params}"


class ToolRegistry:
    """工具注册表 + 统一执行入口。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolInfo] = {}

    def register(
        self,
        *,
        name: str,
        description: str,
        parameters: dict[str, str] | None = None,
        writable: bool = False,
    ):
        """装饰器：把函数注册为 Agent 可调用的工具。"""

        def decorator(func: Callable[..., str]) -> Callable[..., str]:
            if name in self._tools:
                raise ValueError(f"工具重复注册: {name}")
            self._tools[name] = ToolInfo(
                name=name,
                description=description,
                parameters=parameters or {},
                func=func,
                writable=writable,
            )
            return func

        return decorator

    def get(self, name: str) -> ToolInfo | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def render_prompt_section(self) -> str:
        """生成 prompt 中的工具清单（含编号）。"""
        return "\n\n".join(
            f"{i}. {info.render()}" for i, info in enumerate(self._tools.values(), start=1)
        )

    def execute(self, name: str, arguments: dict) -> str:
        """执行工具；任何失败都转成观察文本返回，不抛异常。"""
        info = self.get(name)
        if info is None:
            return f"失败: 未知工具 {name}，可选: {self.names()}"
        try:
            return info.func(**arguments)
        except TypeError as exc:
            return f"失败: 参数与工具定义不匹配 - {exc}"
        except Exception as exc:  # noqa: BLE001 —— 工具失败是"观察"，不是程序异常
            return f"失败: {exc}"
