"""V2.0 诊断服务路由。

设计要点（面试可讲）：
- /diagnose 是同步端点（def 而非 async def）：LLM 调用是阻塞 I/O，
  FastAPI 会自动把同步端点丢进**线程池**执行，事件循环不会被卡死。
  真正的长任务调度交给平台层的本地 TaskManager（V5 本地 exe 不引入 Celery）。
- 错误统一走 HTTPException：客户端拿到的始终是 {"detail": "..."} 结构，
  **错误响应也要有契约**。
"""
import socket
import time
import xml.etree.ElementTree as ET

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from loguru import logger

from ..config import get_settings
from ..llm import LLMError
from ..memory.retriever import CaseRetriever
from .parser import failures_to_text, parse_failures
from .schemas import DiagnoseResponse, ReferenceItem

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """存活探针：演示脚本和运维都用它判断服务是否就绪。"""
    return {"status": "ok", "service": "test-ops-agent", "version": "2.0.0"}


@router.get("/health/db")
def health_db() -> dict:
    """依赖健康检查：MySQL 容器（宿主机端口可配置）是否可达。

    这是"真实依赖"的探针：MySQL 容器停掉时返回 503，
    用于验证 Agent 的自动修复闭环。
    """
    settings = get_settings()
    host, port = settings.db_health_host, settings.db_health_port
    try:
        with socket.create_connection((host, port), timeout=1):
            return {"status": "ok", "dependency": "mysql", "port": port}
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"MySQL 不可达({port}): {exc}") from exc


@router.post("/diagnose", response_model=DiagnoseResponse)
def diagnose(
    request: Request,
    file: UploadFile = File(..., description="pytest --junitxml 生成的 JUnit XML 报告"),
) -> DiagnoseResponse:
    settings = get_settings()

    # 1. 大小防线：超限直接 413，不让异常/恶意文件进入解析
    raw = file.file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413, detail=f"文件超过 {settings.max_upload_bytes} 字节上限"
        )

    # 2. 解析 XML（编码损坏不崩：替换坏字符继续读）
    xml_text = raw.decode("utf-8", errors="replace")
    try:
        failures = parse_failures(xml_text)
    except ET.ParseError as exc:
        raise HTTPException(status_code=400, detail=f"不是合法的 JUnit XML 报告: {exc}") from exc

    # 3. 报告全绿也是合法输入：快速返回，不浪费 LLM 调用
    if not failures:
        return DiagnoseResponse(
            status="ok",
            message="报告中没有失败用例，无需诊断",
            failed_case_count=0,
            failures=[],
        )

    # 4. 先查长期记忆，再把参考资料交给 LLM（记忆不可用时自动降级为空）
    failure_text = failures_to_text(failures)
    retriever = getattr(request.app.state, "retriever", None)
    hits = retriever.retrieve(failure_text) if retriever is not None else []
    references = CaseRetriever.format_references(hits)

    # 5. 复用 V1 的 LLMClient（启动时创建的单例，见 app.py lifespan）
    started = time.perf_counter()
    try:
        diagnosis = request.app.state.llm_client.analyze_log(
            failure_text, references=references
        )
    except LLMError as exc:
        logger.error("LLM 诊断失败: {}", exc)
        raise HTTPException(status_code=502, detail=f"LLM 诊断失败: {exc}") from exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    logger.info(
        "诊断完成: {} 个失败用例, 耗时 {:.0f}ms, 类别={}, 参考案例={} 条",
        len(failures),
        elapsed_ms,
        diagnosis.category,
        len(hits),
    )
    return DiagnoseResponse(
        status="ok",
        failed_case_count=len(failures),
        failures=failures,
        diagnosis=diagnosis,
        processing_time_ms=round(elapsed_ms, 1),
        model=settings.llm_model,
        references=[
            ReferenceItem(
                error_signature=hit.error_signature,
                root_cause=hit.root_cause,
                solution=hit.solution,
                similarity=hit.similarity,
            )
            for hit in hits
        ],
    )
