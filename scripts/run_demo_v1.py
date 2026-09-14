"""V1.0 一键演示：跑挂测试 -> 捕获报错日志 -> LLM 诊断 -> 输出结构化报告。

用法（在项目根目录）：
    python scripts/run_demo_v1.py

预期效果（这就是你未来"灾难恢复"演示视频的第 0 幕）：
    1. pytest 输出 1 failed（故意的除零错误）
    2. 完整报错落到 artifacts/error.log
    3. analyze 输出结构化诊断报告，JSON 落盘
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "artifacts"

# Windows 编码坑：子进程（pytest）在管道里默认用系统 GBK 编码输出中文，
# 强制 utf-8，否则 error.log 里中文会乱码，LLM 看到的就是一坨乱码。
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def run_step(cmd: list[str]) -> int:
    print(f"\n$ {' '.join(cmd)}")
    return subprocess.call(cmd, cwd=ROOT, env=CHILD_ENV)


def main() -> int:
    # 演示脚本自身的输出也强制 UTF-8，否则中文在 Windows 控制台会乱码
    sys.stdout.reconfigure(encoding="utf-8")
    ARTIFACTS.mkdir(exist_ok=True)
    error_log = ARTIFACTS / "error.log"

    # 第 1 幕：运行测试套件（预期失败），完整输出重定向到 error.log
    # 二进制模式写入：子进程字节流原样落盘，避免二次编码转换
    with open(error_log, "wb") as f:
        rc1 = subprocess.call(
            [sys.executable, "-m", "pytest", "tests/fault_injection", "-v"],
            cwd=ROOT,
            stdout=f,
            stderr=subprocess.STDOUT,
            env=CHILD_ENV,
        )
    print(f"\n[第1幕] pytest 退出码 = {rc1}（1 = 有测试失败，符合预期；0 才是全过）", flush=True)

    # 第 2 幕：调用 analyze CLI 诊断刚生成的日志
    rc2 = run_step(
        [
            sys.executable,
            "-m",
            "src.test_ops_agent.analyze",
            str(error_log),
            "--output",
            str(ARTIFACTS / "diagnosis.json"),
        ]
    )
    print(f"\n[第2幕] analyze 退出码 = {rc2}（0 = 诊断成功）", flush=True)
    return 0 if rc2 == 0 else rc2


if __name__ == "__main__":
    sys.exit(main())
