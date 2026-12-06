"""Celery 任务注册测试（不依赖运行中的 Redis）。"""
from src.test_ops_agent.tasks.celery_app import celery_app
from src.test_ops_agent.tasks.repair_tasks import (
    repair_run_task,
    run_cases_task,
    run_pytest_task,
)


def test_tasks_registered():
    assert "test_ops.run_cases" in celery_app.tasks
    assert "test_ops.repair_run" in celery_app.tasks
    assert "test_ops.run_pytest" in celery_app.tasks
    assert run_cases_task.name == "test_ops.run_cases"
    assert repair_run_task.name == "test_ops.repair_run"
    assert run_pytest_task.name == "test_ops.run_pytest"
