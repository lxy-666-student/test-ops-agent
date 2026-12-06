"""打包为单文件 exe（需要先安装 PyInstaller）。

    pip install pyinstaller
    python scripts/build_exe.py

产物：dist/test-ops-agent.exe
注意：打包后在 exe 同目录放置 .env（LLM_API_KEY 等），artifacts/ 会生成在 exe 同目录。
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("请先安装 PyInstaller: pip install pyinstaller")
        return 1

    sep = os.pathsep
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        "test-ops-agent",
        "--add-data",
        f"src/test_ops_agent/static{sep}src/test_ops_agent/static",
        "--collect-all",
        "langgraph",
        "--collect-all",
        "langchain_core",
        "--collect-all",
        "PySide6",
        "--collect-all",
        "sqlite_vec",
        "--windowed",
        "scripts/desktop_launcher.py",
    ]
    print("执行:", " ".join(command))
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
