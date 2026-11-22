"""本地任务管理器测试。"""
import time

from src.test_ops_agent.platform.task_manager import TaskManager


def _wait(manager: TaskManager, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = manager.get(task_id)
        if info["status"] in {"succeeded", "failed"}:
            return info
        time.sleep(0.05)
    raise AssertionError("任务未在超时时间内完成")


def test_task_success(tmp_path):
    manager = TaskManager(tmp_path / "tasks.db")
    try:
        task_id = manager.submit("demo", lambda: {"ok": True})
        info = _wait(manager, task_id)
        assert info["status"] == "succeeded"
        assert info["result"] == {"ok": True}
    finally:
        manager.close()


def test_task_failure_is_recorded(tmp_path):
    manager = TaskManager(tmp_path / "tasks.db")
    try:
        task_id = manager.submit("boom", lambda: 1 / 0)
        info = _wait(manager, task_id)
        assert info["status"] == "failed"
        assert "ZeroDivisionError" in info["error"]
    finally:
        manager.close()
