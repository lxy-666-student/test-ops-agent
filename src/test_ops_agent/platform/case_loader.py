"""YAML → CaseFile，并做 {{var}} 替换。"""
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .model import CaseFile

_VAR_PATTERN = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def load_case_file(path: Path) -> CaseFile:
    """读 YAML 并校验。错误信息要包含文件名和字段位置。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ValueError(f"用例文件不存在: {path}") from exc

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"{path.name}: YAML 解析失败 - {exc}") from exc

    try:
        # Pydantic 会递归构建 RequestSpec / ExpectSpec / TestCase，不需要手动拆分
        return CaseFile.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ValueError(f"{path.name}: 字段校验失败 - {first['loc']} {first['msg']}") from exc


def render(value: Any, env: dict[str, str]) -> Any:
    """递归替换 {{var}}；变量缺失时抛出明确异常。

    返回新对象，不修改入参 —— 避免同一份 CaseFile 被不同环境污染。
    """
    if isinstance(value, str):

        def replace(match: re.Match) -> str:
            key = match.group(1)
            if key not in env:
                raise ValueError(f"未定义变量 {{{{{key}}}}}")
            return env[key]

        return _VAR_PATTERN.sub(replace, value)

    if isinstance(value, dict):
        return {key: render(item, env) for key, item in value.items()}

    if isinstance(value, list):
        return [render(item, env) for item in value]

    return value
