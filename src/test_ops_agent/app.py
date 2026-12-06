"""FastAPI 应用工厂 + 生命周期管理（V2.0 入口）。

启动：python -m uvicorn src.test_ops_agent.app:app --port 8123
（必须在项目根目录执行，与 V1 的 -m 约定一致）

两个面试级设计点：
1. lifespan：LLM 客户端在**启动时创建一次、关停时释放**，所有请求共享。
   为什么不能每请求新建？httpx.Client 内部维护连接池（TCP 连接复用），
   每请求新建 = 每次重新握手 + 泄漏风险。启动时创建还有一个好处：
   Key 没配好会在启动瞬间失败（fail-fast），而不是第一个用户请求时才炸。
2. 请求日志中间件：每个请求记录 方法/路径/状态码/耗时 ——
   这就是 V2.0 "可量化指标"的数据来源。
"""
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from loguru import logger

from .api.async_routes import router as async_router
from .api.platform_routes import router as platform_router
from .api.routes import router
from .api.ws import router as ws_router
from .config import PROJECT_ROOT, get_settings
from .llm import LLMClient
from .logging_config import setup_logging
from .memory.autowrite import CaseWriter
from .memory.embedding import EmbeddingClient
from .memory.retriever import CaseRetriever
from .memory.store import CaseStore
from .platform.repair_service import RepairService
from .platform.run_store import RunStore
from .platform.session_service import SessionService
from .platform.session_store import SessionStore
from .platform.task_manager import TaskManager

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时初始化资源，关停时释放。"""
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_dir)

    # fail-fast：Key 没配，服务直接拒绝启动，别带着病上线
    if not settings.llm_api_key:
        logger.error("未配置 LLM_API_KEY：请检查项目根目录的 .env 文件")
        raise RuntimeError("LLM_API_KEY 未配置")

    app.state.llm_client = LLMClient(settings)
    logger.info("LLM 客户端已就绪，模型={}", settings.llm_model)

    # 长期记忆是"增强项"：初始化失败只降级，不让整个服务起不来
    app.state.embedder = None
    app.state.case_store = None
    app.state.retriever = None
    try:
        embedder = EmbeddingClient(settings)
        store = CaseStore()
        store.init_schema()  # 幂等：表/索引不存在时自动创建
        app.state.embedder = embedder
        app.state.case_store = store
        app.state.retriever = CaseRetriever(
            embedder,
            store,
            top_k=settings.retrieval_top_k,
            min_similarity=settings.retrieval_min_similarity,
        )
        logger.info(
            "长期记忆已就绪（top_k={}, 相似度下限={}）",
            settings.retrieval_top_k,
            settings.retrieval_min_similarity,
        )
    except Exception as exc:  # noqa: BLE001 —— 数据库/网络问题不应阻断诊断服务
        logger.warning("长期记忆初始化失败，诊断将不带参考资料: {}", exc)

    # 平台资源：会话、任务、运行上下文、修复服务
    artifacts = PROJECT_ROOT / "artifacts"
    app.state.session_service = SessionService(SessionStore(artifacts / "sessions.db"))
    app.state.task_manager = TaskManager(artifacts / "tasks.db", max_workers=1)
    app.state.run_store = RunStore(artifacts / "runs.db")
    app.state.memory_writer = (
        CaseWriter(app.state.embedder, app.state.case_store)
        if app.state.embedder is not None and app.state.case_store is not None
        else None
    )
    app.state.repair_service = RepairService(
        case_writer=app.state.memory_writer,
        run_store=app.state.run_store,
    )
    logger.info("平台资源已就绪（sessions/tasks/runs）")

    yield

    app.state.task_manager.close()
    app.state.llm_client.close()
    for attr in ("embedder", "case_store"):  # 逆序释放资源
        resource = getattr(app.state, attr, None)
        if resource is not None:
            resource.close()
    logger.info("LLM 客户端、任务与记忆资源已关闭")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Test Ops Agent",
        description="测试运维智能体：接口用例执行、AI 诊断、环境/代码自愈",
        version="4.8.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "{} {} -> {} ({:.0f}ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    # 路由注册顺序有讲究：API 路由在前，静态文件挂在 "/" 兜底
    app.include_router(router)
    app.include_router(platform_router)
    app.include_router(async_router)
    app.include_router(ws_router)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


# 模块级 app 实例：uvicorn 直接指向它（uvicorn src.test_ops_agent.app:app）
app = create_app()
