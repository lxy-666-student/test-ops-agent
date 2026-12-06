"""PySide6 桌面窗口：本地 exe 的主界面。

设计：
- 后端（FastAPI）在后台线程启动，只监听 127.0.0.1；
- UI 只做三件事：会话列表、发修复请求、轮询任务状态；
- 不嵌入浏览器，不做多窗口管理。
"""
import sys
import threading
import time

import httpx
import uvicorn
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..app import app as fastapi_app

HOST = "127.0.0.1"
PORT = 8123
BASE_URL = f"http://{HOST}:{PORT}"


class Backend:
    """后台启动/停止 uvicorn。"""

    def __init__(self) -> None:
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def _healthy(self) -> bool:
        try:
            return httpx.get(f"{BASE_URL}/health", timeout=1).status_code == 200
        except Exception:
            return False

    def ensure(self) -> bool:
        if self._healthy():
            return True
        self._server = uvicorn.Server(
            uvicorn.Config(fastapi_app, host=HOST, port=PORT, log_level="warning")
        )
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        for _ in range(30):
            time.sleep(0.5)
            if self._healthy():
                return True
        return False

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("TestOps 助手")
        self.resize(1100, 720)

        self.backend = Backend()
        self.current_session: dict | None = None
        self.task_id: str | None = None
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(2000)
        self.poll_timer.timeout.connect(self._poll_task)

        self._build_ui()
        if not self.backend.ensure():
            QMessageBox.critical(self, "启动失败", "后端服务启动失败，请检查日志。")
        else:
            self.load_capabilities()
            self.load_sessions()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        left = QVBoxLayout()
        self.title_input = QLineEdit("代码修复")
        self.project_input = QLineEdit("E:/DevProjects/test-ops-agent/examples/code_project")
        self.new_button = QPushButton("新建会话")
        self.new_button.clicked.connect(self.create_session)
        self.session_list = QListWidget()
        self.session_list.currentItemChanged.connect(self.on_session_selected)
        self.mode_label = QLabel("模式检测中...")
        self.mode_label.setWordWrap(True)

        left.addWidget(QLabel("会话名称"))
        left.addWidget(self.title_input)
        left.addWidget(QLabel("项目路径"))
        left.addWidget(self.project_input)
        left.addWidget(self.new_button)
        left.addWidget(QLabel("历史会话"))
        left.addWidget(self.session_list, 1)
        left.addWidget(self.mode_label)
        left_widget = QWidget()
        left_widget.setLayout(left)
        left_widget.setFixedWidth(320)

        right = QVBoxLayout()
        self.session_title = QLabel("选择或新建会话")
        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.message_input = QLineEdit()
        self.message_input.setPlaceholderText("输入修改要求；留空则根据测试失败自动修复")
        self.send_button = QPushButton("发送 / 修复")
        self.send_button.clicked.connect(self.send)
        self.status = QLabel("")
        self.status.setWordWrap(True)

        right.addWidget(self.session_title)
        right.addWidget(self.transcript, 1)
        right.addWidget(self.message_input)
        right.addWidget(self.send_button)
        right.addWidget(self.status)

        root.addWidget(left_widget)
        root.addLayout(right, 1)

    # ---- API ----
    def load_capabilities(self) -> None:
        try:
            data = httpx.get(f"{BASE_URL}/capabilities", timeout=5).json()
        except Exception as exc:  # noqa: BLE001
            self.mode_label.setText(f"能力检测失败：{exc}")
            return
        if data.get("docker"):
            self.mode_label.setText("模式：诊断 + 可执行运维（Docker 可用）")
        else:
            self.mode_label.setText("模式：只读诊断（未检测到 Docker，安装 Docker Desktop 后可解锁运维）")

    def load_sessions(self, select_id: str | None = None) -> None:
        try:
            sessions = httpx.get(f"{BASE_URL}/sessions", timeout=10).json()
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"加载会话失败：{exc}")
            return

        self.session_list.blockSignals(True)
        self.session_list.clear()
        target_row = 0
        for index, session in enumerate(sessions):
            item = QListWidgetItem(
                f"{session['title']}（{session['round_count']} 轮）"
            )
            item.setData(Qt.UserRole, session["id"])
            self.session_list.addItem(item)
            if select_id and session["id"] == select_id:
                target_row = index
        self.session_list.blockSignals(False)

        if sessions:
            self.session_list.setCurrentRow(target_row)

    def create_session(self) -> None:
        title = self.title_input.text().strip() or "代码修复"
        project = self.project_input.text().strip()
        if not project:
            QMessageBox.warning(self, "提示", "请填写项目路径")
            return
        try:
            response = httpx.post(
                f"{BASE_URL}/sessions",
                json={"title": title, "project_root": project, "test_tool": "pytest"},
                timeout=10,
            )
            response.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "创建失败", str(exc))
            return
        self.load_sessions(select_id=response.json()["id"])

    def on_session_selected(self, item: QListWidgetItem, _previous=None) -> None:
        if item is None:
            return
        session_id = item.data(Qt.UserRole)
        try:
            session = httpx.get(f"{BASE_URL}/sessions/{session_id}", timeout=10).json()
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"读取会话失败：{exc}")
            return
        self.current_session = session
        self.session_title.setText(session["title"])
        self.render_rounds(session)

    def render_rounds(self, session: dict) -> None:
        lines: list[str] = []
        for round_ in session.get("rounds", []):
            question = next(
                (
                    message["content"]
                    for message in round_.get("messages", [])
                    if message.get("type") == "user_question"
                ),
                "",
            )
            lines.append(f"【你】{question}")
            outcome = round_.get("outcome")
            if outcome:
                label = "成功" if outcome.get("claimed_success") else "失败"
                lines.append(f"【Agent】{label}")
                lines.append(f"  根因：{outcome.get('root_cause', '')}")
                lines.append(f"  修复：{outcome.get('solution', '')}")
                lines.append(f"  证据：{outcome.get('evidence', '')}")
            lines.append("")
        self.transcript.setPlainText("\n".join(lines) if lines else "暂无对话")

    def send(self) -> None:
        if not self.current_session:
            QMessageBox.warning(self, "提示", "请先选择或新建会话")
            return
        context = self.current_session.get("context", {})
        project = context.get("project_root") or self.project_input.text().strip()
        if not project:
            QMessageBox.warning(self, "提示", "会话没有绑定项目路径")
            return

        message = self.message_input.text().strip() or None
        self.send_button.setEnabled(False)
        self.status.setText("提交任务中...")
        try:
            response = httpx.post(
                f"{BASE_URL}/sessions/{self.current_session['id']}/code-repair",
                json={
                    "project_root": project,
                    "message": message,
                    "tool": context.get("test_tool") or "pytest",
                },
                timeout=10,
            )
            response.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            self.send_button.setEnabled(True)
            self.status.setText(f"提交失败：{exc}")
            return

        self.task_id = response.json()["task_id"]
        self.status.setText(f"任务执行中：{self.task_id}")
        self.poll_timer.start()

    def _poll_task(self) -> None:
        if not self.task_id:
            self.poll_timer.stop()
            return
        try:
            info = httpx.get(f"{BASE_URL}/tasks/{self.task_id}", timeout=10).json()
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"查询任务失败：{exc}")
            return

        self.status.setText(f"任务状态：{info['status']}")
        if info["status"] not in {"succeeded", "failed"}:
            return

        self.poll_timer.stop()
        self.send_button.setEnabled(True)
        current_id = self.current_session["id"] if self.current_session else None
        self.task_id = None

        if info["status"] == "failed":
            self.status.setText(f"任务失败：{info.get('error', '')}")
            return

        result = info.get("result") or {}
        self.status.setText(f"任务完成：{result.get('status', '')}")
        self.message_input.clear()
        self.load_sessions(select_id=current_id)

    def closeEvent(self, event) -> None:
        self.backend.stop()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
