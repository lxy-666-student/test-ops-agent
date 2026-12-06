"""WebSocket 实时日志：把 logs/app_*.log 的新增内容推给前端。

用途：修复/测试是长任务，前端可以实时看到日志，而不是等任务结束。
"""
import asyncio
from pathlib import Path

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from loguru import logger

from ..config import get_settings

router = APIRouter()


@router.websocket("/ws/logs")
async def ws_logs(websocket: WebSocket) -> None:
    await websocket.accept()
    settings = get_settings()
    log_dir = Path(settings.log_dir)

    current: Path | None = None
    offset = 0

    try:
        while True:
            files = sorted(log_dir.glob("app_*.log"))
            if files:
                latest = files[-1]
                if latest != current:
                    current = latest
                    offset = 0
                try:
                    size = latest.stat().st_size
                except OSError:
                    size = offset
                if size > offset:
                    with latest.open("r", encoding="utf-8", errors="replace") as handle:
                        handle.seek(offset)
                        chunk = handle.read()
                    offset = size
                    if chunk:
                        await websocket.send_text(chunk[-4000:])
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
    except Exception:  # noqa: BLE001 —— 连接断开/文件被轮转都不应拖垮进程
        logger.exception("WebSocket 日志推送失败")
        try:
            await websocket.close()
        except Exception:
            pass
