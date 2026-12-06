"""Celery 异步 API（V5 服务端模式）。

本地 exe 仍用 /runs、/repairs + 本地 TaskManager；
需要多 worker/服务端部署时，用 /async/* 走 Celery + Redis。
"""
from celery.result import AsyncResult
from fastapi import APIRouter

from ..tasks.celery_app import celery_app
from ..tasks.repair_tasks import repair_run_task, run_cases_task, run_pytest_task
from .platform_schemas import (
    RepairRunRequest,
    RunCasesRequest,
    RunPytestRequest,
    TaskResponse,
)

router = APIRouter(prefix="/async", tags=["async"])


@router.post("/runs", response_model=TaskResponse)
def async_run_cases(req: RunCasesRequest) -> TaskResponse:
    task = run_cases_task.delay(req.cases_path, req.base_url)
    return TaskResponse(task_id=task.id)


@router.post("/repairs", response_model=TaskResponse)
def async_repair(req: RepairRunRequest) -> TaskResponse:
    task = repair_run_task.delay(
        req.run_id,
        req.group_ids or None,
        req.case_ids or None,
        req.env_hint,
    )
    return TaskResponse(task_id=task.id)


@router.post("/pytest", response_model=TaskResponse)
def async_pytest(req: RunPytestRequest) -> TaskResponse:
    task = run_pytest_task.delay(req.project_path, req.args)
    return TaskResponse(task_id=task.id)


@router.get("/tasks/{task_id}")
def async_task(task_id: str) -> dict:
    result = AsyncResult(task_id, app=celery_app)
    payload = {
        "task_id": task_id,
        "status": result.state,
        "result": None,
        "error": None,
    }
    if result.successful():
        payload["result"] = result.result
    elif result.failed():
        payload["error"] = str(result.result)
    return payload
