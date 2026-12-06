"""本地桌面启动器（PySide6）。

源码运行：
    python scripts/desktop_launcher.py

打包后：
    双击 test-ops-agent.exe，打开原生桌面窗口（不是浏览器）。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    try:
        from src.test_ops_agent.ui.desktop import main as ui_main
    except ImportError as exc:
        print("未安装 PySide6，请先执行：pip install -r requirements-ui.txt")
        print(f"详细错误: {exc}")
        return 1
    return ui_main()


if __name__ == "__main__":
    sys.exit(main())
