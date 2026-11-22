"""本地桌面启动器：启动本地服务并打开浏览器（不暴露公网地址）。

源码运行：
    python scripts/desktop_launcher.py

打包后：
    双击 test-ops-agent.exe，自动打开 http://127.0.0.1:8123/platform.html
"""
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn

from src.test_ops_agent.app import app

HOST = "127.0.0.1"
PORT = 8123


def _open_browser() -> None:
    time.sleep(2)
    webbrowser.open(f"http://{HOST}:{PORT}/platform.html")


def main() -> None:
    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
