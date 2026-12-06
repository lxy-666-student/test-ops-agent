"""代码修改工具集：读写/搜索/构建测试，全部限定在 workspace 根目录内。

安全边界（面试可讲）：
- 路径沙箱：所有路径 resolve 后必须位于 workspace 内，拒绝 `..` 和外部软链接；
- 写操作受 `allow_write` 开关控制，且限制单文件大小；
- 构建/测试只允许白名单工具（pytest/mvn/gradle/cmake/make），不提供任意 shell；
- 忽略 .git/.venv/node_modules 等目录，避免读爆上下文。

注意：构建/测试会执行项目代码，本质上就是代码执行；只应在可信项目上使用。
"""
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from git import InvalidGitRepositoryError, NoSuchPathError, Repo
from loguru import logger

from .contracts import FinishPayload
from .tool_registry import ToolRegistry

IGNORE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "target",
    "build",
    "dist",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
}
MAX_READ_LINES = 200
MAX_READ_BYTES = 20_000
MAX_WRITE_BYTES = 200_000
MAX_SEARCH_RESULTS = 50
MAX_FILE_BYTES = 1_000_000
MAX_COMMAND_OUTPUT = 4_000
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".pdf", ".zip", ".gz",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".class", ".jar", ".woff",
    ".woff2", ".ttf", ".mp4", ".mp3",
}
# 敏感文件：内容会被发送给模型，默认禁止读取
SENSITIVE_NAMES = {
    ".env", ".env.local", ".env.production", "id_rsa", "id_ed25519",
    "credentials", "secrets.yaml", "secrets.yml",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".pfx", ".p12"}


def _is_sensitive(path: Path) -> bool:
    return path.name in SENSITIVE_NAMES or path.suffix.lower() in SENSITIVE_SUFFIXES

# 构建/测试白名单：工具名 -> (命令前缀, 默认参数)
TEST_TOOLS = {
    "mvn": (["mvn"], ["-q", "test"]),
    "gradle": (["gradle"], ["test", "--console=plain"]),
    "cmake": (["cmake"], ["--build", "build"]),
    "make": (["make"], []),
}


@dataclass
class CommandResult:
    """命令执行结果（供 verify 节点使用）。"""

    command: list[str]
    return_code: int
    output: str

    @property
    def ok(self) -> bool:
        return self.return_code == 0

    def summary(self, limit: int = 1500) -> str:
        tail = self.output[-limit:]
        return f"命令: {' '.join(self.command)}\n退出码: {self.return_code}\n{tail}"


def detect_python(root: Path) -> str:
    """优先使用项目自己的 venv，避免依赖不匹配。"""
    candidates = [root / ".venv" / "Scripts" / "python.exe", root / ".venv" / "bin" / "python"]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run_test_command(tool: str, args: list[str] | None, root: Path, timeout: int = 300) -> CommandResult:
    """在 workspace 根目录执行白名单测试命令。"""
    if isinstance(args, str):  # 模型偶尔把列表写成字符串，兜底避免逐字符展开
        args = [args]

    if tool == "pytest":
        command = [detect_python(root), "-m", "pytest", *(args if args else ["-q"])]
    elif tool in TEST_TOOLS:
        prefix, defaults = TEST_TOOLS[tool]
        command = [*prefix, *(args if args else defaults)]
    else:
        allowed = ["pytest", *TEST_TOOLS]
        return CommandResult([tool], 1, f"不允许的测试工具: {tool}，可选: {allowed}")
    try:
        proc = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=CHILD_ENV,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(command, 124, f"命令超时（>{timeout}s）")
    except OSError as exc:
        return CommandResult(command, 127, f"命令启动失败: {exc}")
    output = (proc.stdout or "") + (proc.stderr or "")
    return CommandResult(command, proc.returncode, output[-MAX_COMMAND_OUTPUT:])


class Workspace:
    """路径沙箱。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"项目目录不存在: {root}")

    def resolve(self, path: str) -> Path:
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        candidate = candidate.resolve()
        if candidate != self.root and not candidate.is_relative_to(self.root):
            raise ValueError(f"路径越界（只允许访问项目目录内）: {path}")
        return candidate

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


def _iter_files(root: Path, pattern: str):
    for path in root.rglob(pattern):
        if not path.is_file():
            continue
        if any(part in IGNORE_DIRS for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() in BINARY_SUFFIXES or _is_sensitive(path):
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        yield path


def build_code_registry(
    root: str | Path,
    allow_write: bool = True,
    allow_build: bool = True,
) -> ToolRegistry:
    """按项目根目录构建一套代码工具。"""
    workspace = Workspace(root)
    registry = ToolRegistry()

    @registry.register(
        name="list_dir",
        description="列出目录下的文件和子目录（自动忽略 .git/.venv/node_modules 等）。",
        parameters={"path": "相对项目根目录的路径，默认 '.'"},
    )
    def list_dir(path: str = ".") -> str:
        try:
            target = workspace.resolve(path)
        except ValueError as exc:
            return f"失败: {exc}"
        if not target.is_dir():
            return f"失败: 不是目录 {path}"
        lines = []
        for entry in sorted(target.iterdir())[:200]:
            if entry.name in IGNORE_DIRS:
                continue
            kind = "dir " if entry.is_dir() else "file"
            size = entry.stat().st_size if entry.is_file() else 0
            lines.append(f"{kind}\t{workspace.rel(entry)}\t{size}")
        return "\n".join(lines) or "(空目录)"

    @registry.register(
        name="read_file",
        description="读取文本文件内容，带行号；单次最多 200 行 / 20KB。",
        parameters={
            "path": "相对项目根目录的文件路径",
            "start_line": "起始行号，默认 1",
            "max_lines": "最多读取行数，默认 200",
        },
    )
    def read_file(path: str, start_line: int = 1, max_lines: int = MAX_READ_LINES) -> str:
        try:
            target = workspace.resolve(path)
        except ValueError as exc:
            return f"失败: {exc}"
        if not target.is_file():
            return f"失败: 文件不存在 {path}"
        if _is_sensitive(target):
            return "失败: 敏感文件（如 .env / 密钥）不允许读取"
        if target.stat().st_size > MAX_FILE_BYTES:
            return f"失败: 文件过大（>{MAX_FILE_BYTES} 字节）"
        text = target.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        start = max(1, start_line)
        end = min(len(lines), start + min(max_lines, MAX_READ_LINES) - 1)
        numbered = [f"{i:>5}| {lines[i - 1]}" for i in range(start, end + 1)]
        header = f"# {workspace.rel(target)}（共 {len(lines)} 行，显示 {start}-{end}）"
        return header + "\n" + "\n".join(numbered)

    @registry.register(
        name="search_code",
        description="按正则搜索代码，返回 文件:行号:内容；最多 50 条。",
        parameters={
            "query": "正则表达式",
            "path": "搜索目录，默认 '.'",
            "file_glob": "文件通配符，默认 '*'",
        },
    )
    def search_code(query: str, path: str = ".", file_glob: str = "*") -> str:
        try:
            pattern = re.compile(query)
            target = workspace.resolve(path)
        except (re.error, ValueError) as exc:
            return f"失败: {exc}"
        if not target.is_dir():
            return f"失败: 不是目录 {path}"
        results = []
        for file in _iter_files(target, file_glob):
            try:
                for lineno, line in enumerate(
                    file.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
                ):
                    if pattern.search(line):
                        results.append(f"{workspace.rel(file)}:{lineno}: {line.strip()[:200]}")
                        if len(results) >= MAX_SEARCH_RESULTS:
                            return "\n".join(results) + "\n...（已截断）"
            except OSError:
                continue
        return "\n".join(results) or "(没有匹配)"

    @registry.register(
        name="project_info",
        description="识别项目类型（Python/Java/C/Agent）及构建文件，帮助选择测试命令。",
        parameters={},
    )
    def project_info() -> str:
        markers = {
            "Python": ["pyproject.toml", "requirements.txt", "setup.py", "Pipfile"],
            "Java-Maven": ["pom.xml"],
            "Java-Gradle": ["build.gradle", "build.gradle.kts"],
            "C-CMake": ["CMakeLists.txt"],
            "C-Make": ["Makefile", "makefile"],
        }
        found = []
        for kind, files in markers.items():
            for name in files:
                if (workspace.root / name).exists():
                    found.append(f"{kind}: {name}")
        py_files = list(_iter_files(workspace.root, "*.py"))[:5]
        if py_files:
            found.append("Python 源文件示例: " + ", ".join(workspace.rel(p) for p in py_files))
        return "\n".join(found) or "未识别到已知项目类型"

    @registry.register(
        name="git_status",
        description="查看项目 git 工作区状态（只读）。",
        parameters={},
    )
    def git_status() -> str:
        return _git(workspace, ["status", "--short"])

    @registry.register(
        name="git_diff",
        description="查看 git 差异（只读），可指定文件。",
        parameters={"path": "可选，相对路径"},
    )
    def git_diff(path: str | None = None) -> str:
        args = ["diff"]
        if path:
            try:
                args.append(workspace.rel(workspace.resolve(path)))
            except ValueError as exc:
                return f"失败: {exc}"
        return _git(workspace, args)

    @registry.register(
        name="git_log",
        description="查看最近提交记录（hash/时间/作者/说明），用于失败归因。",
        parameters={"limit": "返回条数，默认 5，最多 20"},
    )
    def git_log(limit: int = 5) -> str:
        try:
            repo = Repo(workspace.root)
        except (InvalidGitRepositoryError, NoSuchPathError):
            return "失败: 当前目录不是 Git 仓库"
        lines = []
        for commit in repo.iter_commits(max_count=min(max(limit, 1), 20)):
            message = commit.message.strip().splitlines()[0][:100]
            lines.append(
                f"{commit.hexsha[:8]} {commit.committed_datetime:%Y-%m-%d %H:%M} "
                f"{commit.author.name}: {message}"
            )
        return "\n".join(lines) or "(无提交)"

    if allow_write:

        @registry.register(
            name="replace_in_file",
            description="在文件中精确替换一段文本（最小改动，推荐用于修 bug）。",
            parameters={
                "path": "相对路径",
                "old_text": "要被替换的原文（必须唯一或与 count 一致）",
                "new_text": "替换后的文本",
                "count": "期望匹配次数，默认 1",
            },
            writable=True,
        )
        def replace_in_file(path: str, old_text: str, new_text: str, count: int = 1) -> str:
            try:
                target = workspace.resolve(path)
            except ValueError as exc:
                return f"失败: {exc}"
            if not target.is_file():
                return f"失败: 文件不存在 {path}"
            text = target.read_text(encoding="utf-8", errors="replace")
            occurrences = text.count(old_text)
            if occurrences == 0:
                return "失败: 未找到要替换的文本"
            if occurrences != count:
                return f"失败: 匹配到 {occurrences} 处，期望 {count} 处；请提供更精确的文本"
            if len(new_text.encode("utf-8")) > MAX_WRITE_BYTES:
                return "失败: 替换内容过大"
            target.write_text(text.replace(old_text, new_text, count), encoding="utf-8")
            return f"已修改 {workspace.rel(target)}"

        @registry.register(
            name="create_file",
            description="创建新文件；文件已存在时失败。",
            parameters={"path": "相对路径", "content": "文件内容"},
            writable=True,
        )
        def create_file(path: str, content: str) -> str:
            try:
                target = workspace.resolve(path)
            except ValueError as exc:
                return f"失败: {exc}"
            if target.exists():
                return f"失败: 文件已存在 {path}"
            if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
                return "失败: 内容过大"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"已创建 {workspace.rel(target)}"

        @registry.register(
            name="write_file",
            description="覆盖写入文件；已存在时必须显式 overwrite=true。",
            parameters={"path": "相对路径", "content": "文件内容", "overwrite": "是否允许覆盖，默认 false"},
            writable=True,
        )
        def write_file(path: str, content: str, overwrite: bool = False) -> str:
            try:
                target = workspace.resolve(path)
            except ValueError as exc:
                return f"失败: {exc}"
            if target.exists() and not overwrite:
                return f"失败: 文件已存在，如需覆盖请设置 overwrite=true"
            if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
                return "失败: 内容过大"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"已写入 {workspace.rel(target)}"

    if allow_build:

        @registry.register(
            name="run_tests",
            description="运行项目测试/构建：pytest / mvn / gradle / cmake / make（白名单）。",
            parameters={
                "tool": "测试工具名",
                "args": "可选参数列表，例如 ['-q'] 或 ['-Dtest=TestCalc']",
            },
            writable=True,
        )
        def run_tests(tool: str, args: list[str] | None = None) -> str:
            result = run_test_command(tool, args, workspace.root)
            return result.summary()

    # 代码修复也需要 finish 结束对话
    from .tools import finish

    registry.register(
        name="finish",
        description="结束任务并提交结论；success=true 时必须给出 root_cause/solution/evidence。",
        schema_model=FinishPayload,
    )(finish)

    logger.info("代码工具已注册: {}", registry.names())
    return registry


def _git(workspace: Workspace, args: list[str]) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(workspace.root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"失败: {exc}"
    output = (proc.stdout or "") + (proc.stderr or "")
    return output[:3000] or "(无输出)"
