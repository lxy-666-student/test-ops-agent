"""一键重置 V1.0：删除所有"可再生"产物（日志/报告/缓存）。

只删可再生的东西，绝不碰源代码、.env、Git 历史 —— 可以放心反复跑。

用法（在项目根目录）：
    python scripts/clean_v1.py
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    # 可再生目录
    for name in ("artifacts", "logs", ".pytest_cache"):
        target = ROOT / name
        if target.exists():
            shutil.rmtree(target)
            print(f"已删除 {target.relative_to(ROOT)}")
    # 所有 __pycache__（Python 字节码缓存，跳过 .venv 内部）
    for cache in ROOT.rglob("__pycache__"):
        if ".venv" not in cache.parts:
            shutil.rmtree(cache)
            print(f"已删除 {cache.relative_to(ROOT)}")
    print("重置完成。重新演示：python scripts/run_demo_v1.py")


if __name__ == "__main__":
    main()
