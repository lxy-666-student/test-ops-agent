"""Celery 任务：运行 YAML 用例、修复失败组。

注意：Celery worker 与 API 是不同进程；两者通过 SQLite（artifacts/runs.db）
共享运行上下文。生产多机部署时应把 RunStore 换成 PostgreSQL。
"""
from pathlib import Path

from loguru import logger

from ..agent.code_tools import run_test_command
from ..config import PROJECT_ROOT, get_settings
from ..memory.autowrite import CaseWriter
from ..memory.embedding import EmbeddingClient
from ..memory.store import CaseStore
from ..platform.case_loader import load_case_file
from ..platform.repair_service import RepairService
from ..platform.run_store import RunStore
from .celery_app import celery_app


def _build_service() -> tuple[RepairService, list]:
    """任务内自建依赖（worker 没有 FastAPI 的 app.state）。"""
    settings = get_settings()
    run_store = RunStore(PROJECT_ROOT / "artifacts" / "runs.db")

    embedder = store = writer = None
    try:
        embedder = EmbeddingClient(settings)
        store = CaseStore()
        store.init_schema()
        writer = CaseWriter(embedder, store)
    except Exception as exc:  # noqa: BLE001 —— 记忆不可用不影响修复
        logger.warning("Celery 任务中记忆不可用: {}", exc)

    service = RepairService(case_writer=writer, run_store=run_store)
    return service, [store, embedder]


def _close(resources: list) -> None:
    for resource in resources:
        if resource is not None:
            resource.close()


@celery_app.task(name="test_ops.run_cases")
def run_cases_task(cases_path: str, base_url: str | None = None) -> dict:
    """异步运行 YAML 用例，返回 run_id + 结构化结果。"""
    case_file = load_case_file(Path(cases_path))
    env = dict(case_file.environment)
    if base_url:
        env["base_url"] = base_url
    if "base_url" not in env:
        raise ValueError("缺少 base_url")

    service, resources = _build_service()
    try:
        run_id, run = service.start_run(case_file.cases, env)
        return {"run_id": run_id, "result": run.model_dump(mode="json")}
    finally:
        _close(resources)


@celery_app.task(name="test_ops.run_pytest")
def run_pytest_task(project_path: str, args: list[str] | None = None) -> dict:
    """在指定项目里异步运行 pytest（原始 V5 要求的 pytest 套件任务）。

    安全说明：project_path 由调用方给出，只应在可信项目上使用。
    """
    project = Path(project_path).resolve()
    if not project.is_dir():
        raise ValueError(f"项目目录不存在: {project}")
    result = run_test_command("pytest", args, project)
    return {
        "ok": result.ok,
        "return_code": result.return_code,
        "output": result.output,
    }


@celery_app.task(name="test_ops.repair_run")
def repair_run_task(
    run_id: str,
    group_ids: list[str] | None = None,
    case_ids: list[str] | None = None,
    env_hint: str = "",
) -> list[dict]:
    """异步修复一个 run 的失败组，返回 RepairResult 列表。"""
    service, resources = _build_service()
    try:
        results = service.repair(run_id, group_ids, case_ids, env_hint)
        return [result.model_dump(mode="json") for result in results]
    finally:
        _close(resources)
