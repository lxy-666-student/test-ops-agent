"""Celery 应用（V5 服务端模式）。

本地 exe 默认使用 platform/task_manager.py 的本地任务管理器；
需要多进程/可横向扩展的服务端部署时，才启用 Celery + Redis。
"""
from celery import Celery

from ..config import get_settings

settings = get_settings()

celery_app = Celery(
    "test_ops_agent",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["src.test_ops_agent.tasks.repair_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=False,
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
)
