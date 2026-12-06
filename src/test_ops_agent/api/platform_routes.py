"""平台 API：会话、代码修复、用例运行、环境修复、任务状态。

所有路由都面向本地单用户使用；不提供公网鉴权。
"""
from functools import partial
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from loguru import logger

from ..agent.code_tools import build_code_registry, run_test_command
from ..platform.agent_runner import CODE_REPAIR_SYSTEM_PROMPT
from ..platform.case_loader import load_case_file
from ..platform.session_models import Session, SessionContext, SessionSummary
from .platform_schemas import (
    CodeRepairRequest,
    CreateSessionRequest,
    RepairRunRequest,
    RunCasesRequest,
    RunCasesResponse,
    TaskResponse,
)

router = APIRouter(tags=["platform"])


# ---------------- 能力检测 ----------------
@router.get("/capabilities")
def capabilities() -> dict:
    """检测 Docker 是否可用：可用则解锁"可执行运维"模式。"""
    docker_ok = False
    try:
        import docker

        docker_ok = bool(docker.from_env().ping())
    except Exception:  # noqa: BLE001 —— 没装/没启动 Docker 都只是降级
        docker_ok = False
    return {
        "docker": docker_ok,
        "modes": ["diagnose"] + (["operate"] if docker_ok else []),
    }


# ---------------- 会话 ----------------
@router.post("/sessions", response_model=Session)
def create_session(req: CreateSessionRequest, request: Request) -> Session:
    context = SessionContext(
        project_root=req.project_root,
        test_tool=req.test_tool,
        test_args=req.test_args,
    )
    return request.app.state.session_service.create(req.title, context)


@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions(request: Request, limit: int = 50) -> list[SessionSummary]:
    return request.app.state.session_service.list_sessions(limit=limit)


@router.get("/sessions/{session_id}", response_model=Session)
def get_session(session_id: str, request: Request) -> Session:
    try:
        return request.app.state.session_service.get(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------- 代码修复（异步） ----------------
def _run_code_repair(
    session_service,
    case_writer,
    session_id: str,
    project: Path,
    req: CodeRepairRequest,
) -> dict:
    registry = build_code_registry(project, allow_write=not req.no_write, allow_build=True)
    initial = run_test_command(req.tool, req.test_args, project)

    session_service.update_context(
        session_id,
        project_root=str(project),
        test_tool=req.tool,
        test_args=req.test_args,
    )

    if initial.ok and not req.message:
        return {
            "session_id": session_id,
            "status": "no_repair_needed",
            "verification": initial.summary(),
        }

    if req.message:
        question = f"{req.message}\n\n当前测试输出（末尾）:\n{initial.output[-2000:]}"
    else:
        question = (
            f"测试失败，请定位并修复代码 bug。\n"
            f"测试命令: {' '.join(initial.command)}\n"
            f"输出（末尾）:\n{initial.output[-2500:]}"
        )

    session, result = session_service.run_round(
        session_id,
        question,
        system_prompt=CODE_REPAIR_SYSTEM_PROMPT,
        verify_fn=lambda: run_test_command(req.tool, req.test_args, project),
        tool_registry=registry,
        case_writer=case_writer,
        error_signature=f"代码修复[{project.name}]: {initial.output[-200:]}",
    )
    return {
        "session_id": session.id,
        "status": result.status,
        "verification": result.verification_message,
        "persist_result": result.persist_result,
        "outcome": result.agent_round.outcome.model_dump() if result.agent_round.outcome else None,
    }


@router.post("/sessions/{session_id}/code-repair", response_model=TaskResponse)
def start_code_repair(session_id: str, req: CodeRepairRequest, request: Request) -> TaskResponse:
    try:
        request.app.state.session_service.get(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    project = Path(req.project_root).resolve()
    if not project.is_dir():
        raise HTTPException(status_code=400, detail=f"项目目录不存在: {project}")

    task_id = request.app.state.task_manager.submit(
        "code_repair",
        partial(
            _run_code_repair,
            request.app.state.session_service,
            request.app.state.memory_writer,
            session_id,
            project,
            req,
        ),
    )
    return TaskResponse(task_id=task_id)


# ---------------- YAML 用例运行 / 环境修复 ----------------
@router.post("/runs", response_model=RunCasesResponse)
def run_cases_api(req: RunCasesRequest, request: Request) -> RunCasesResponse:
    path = Path(req.cases_path)
    try:
        case_file = load_case_file(path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    env = dict(case_file.environment)
    if req.base_url:
        env["base_url"] = req.base_url
    if "base_url" not in env:
        raise HTTPException(status_code=400, detail="缺少 base_url")

    run_id, result = request.app.state.repair_service.start_run(case_file.cases, env)
    return RunCasesResponse(run_id=run_id, result=result)


@router.post("/repairs", response_model=TaskResponse)
def start_repair(req: RepairRunRequest, request: Request) -> TaskResponse:
    task_id = request.app.state.task_manager.submit(
        "repair",
        partial(
            request.app.state.repair_service.repair,
            req.run_id,
            req.group_ids or None,
            req.case_ids or None,
            req.env_hint,
        ),
    )
    return TaskResponse(task_id=task_id)


# ---------------- 任务状态 ----------------
@router.get("/tasks/{task_id}")
def get_task(task_id: str, request: Request) -> dict:
    try:
        return request.app.state.task_manager.get(task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
