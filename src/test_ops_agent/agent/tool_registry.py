"""工具注册表（V4.0）：工具的**唯一事实来源**，输出标准 Function Schema。

与"提示词里写工具说明"的本质区别：
- 工具定义以 JSON Schema 形式通过 API 的 `tools` 参数下发；
- 模型返回标准的 `tool_calls`（id + name + arguments），而不是自造 JSON 字符串；
- 参数结构由 Schema 约束，协议层保证调用格式。

Schema 来源（优先级）：
1. 显式传入的 Pydantic 模型（适合复杂参数，如 finish）；
2. 从函数签名 + 类型注解自动生成（适合简单参数）。
"""
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, get_type_hints

from pydantic import BaseModel, Field, create_model


def _schema_from_signature(func: Callable, descriptions: dict[str, str]) -> dict:
    """从函数签名生成 JSON Schema（Pydantic 负责类型映射）。"""
    signature = inspect.signature(func)
    hints = get_type_hints(func)
    fields: dict[str, tuple[Any, Any]] = {}
    for name, param in signature.parameters.items():
        annotation = hints.get(name, str)
        description = descriptions.get(name, "")
        if param.default is inspect.Parameter.empty:
            fields[name] = (annotation, Field(..., description=description))
        else:
            fields[name] = (annotation, Field(default=param.default, description=description))

    model = create_model(f"{func.__name__}_Args", **fields)
    schema = model.model_json_schema()
    schema.pop("title", None)
    return schema


@dataclass(frozen=True)
class ToolInfo:
    """一个工具的元信息 + 实现。"""

    name: str
    description: str
    parameters_schema: dict
    func: Callable[..., str]
    writable: bool = field(default=False)

    def to_openai_tool(self) -> dict:
        """OpenAI 兼容协议的 function 定义。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema,
            },
        }

    def render_text(self) -> str:
        """文本渲染（仅保留给手写 ReAct 教学版本使用）。"""
        properties = self.parameters_schema.get("properties", {})
        required = set(self.parameters_schema.get("required", []))
        lines = []
        for param, spec in properties.items():
            mark = "必填" if param in required else "可选"
            lines.append(f"     - {param}（{mark}）: {spec.get('description', '')}")
        return f"{self.name}\n   作用：{self.description}\n   参数：\n" + (
            "\n".join(lines) if lines else "     无"
        )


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
        schema_model: type[BaseModel] | None = None,
        writable: bool = False,
    ):
        """装饰器：注册工具。parameters 用于给自动生成的 Schema 补参数说明。"""
        descriptions = parameters or {}

        def decorator(func: Callable[..., str]) -> Callable[..., str]:
            if name in self._tools:
                raise ValueError(f"工具重复注册: {name}")
            schema = (
                schema_model.model_json_schema()
                if schema_model is not None
                else _schema_from_signature(func, descriptions)
            )
            schema.pop("title", None)
            self._tools[name] = ToolInfo(
                name=name,
                description=description,
                parameters_schema=schema,
                func=func,
                writable=writable,
            )
            return func

        return decorator

    def get(self, name: str) -> ToolInfo | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def openai_tools(self) -> list[dict]:
        """下发给模型的 tools 参数。"""
        return [info.to_openai_tool() for info in self._tools.values()]

    def render_prompt_section(self) -> str:
        """文本工具清单（仅手写 ReAct 教学版本使用）。"""
        return "\n\n".join(
            f"{i}. {info.render_text()}" for i, info in enumerate(self._tools.values(), start=1)
        )

    def execute(self, name: str, arguments: dict) -> str:
        """执行工具；任何失败都转成观察文本返回，不抛异常。"""
        info = self.get(name)
        if info is None:
            return f"失败: 未知工具 {name}，可选: {self.names()}"
        try:
            return info.func(**arguments)
        except TypeError as exc:
            return f"失败: 参数与工具 Schema 不匹配 - {exc}"
        except Exception as exc:  # noqa: BLE001 —— 工具失败是"观察"，不是程序异常
            return f"失败: {exc}"
