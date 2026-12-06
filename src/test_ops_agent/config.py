"""全局配置：集中管理环境变量与运行参数（.env 注入）。

铁律：敏感信息（API Key）绝不硬编码，一律走 .env；
      .env 必须进 .gitignore —— 这是安全红线，面试必考。
"""
import sys
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

if getattr(sys, "frozen", False):
    # PyInstaller 打包后：.env / artifacts 放在 exe 同目录
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    # 源码运行：config.py 位于 src/test_ops_agent/ 下，向上三级即根目录
    PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """应用配置。字段名与 .env 中的变量名一一对应（大小写不敏感）。"""

    # ---- LLM 服务配置（默认走阿里云百炼 DashScope 的 OpenAI 兼容接口）----
    llm_api_key: str = ""
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_model: str = "qwen-plus"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3

    embedding_model: str = "text-embedding-v3"
    embedding_dimensions: int = 1024  # ← 这个数字一旦建表就锁死，见下方警告
    embedding_batch_size: int = 10

    # ---- 检索（V4.0）：每次诊断注入的参考案例数量 ----
    retrieval_top_k: int = 3
    # 相似度下限：低于它视为"没有相关案例"。该值不可跨模型通用，
    # 需按实测校准（本项目无关句子基线约 0.34，相关案例 0.65+，故取 0.5）。
    retrieval_min_similarity: float = 0.5

    # ---- 向量库（V4.0）：宿主端口 5434，避开本机可能占用的 5432/5433 ----
    # connect_timeout：Docker 没启动时 5 秒内失败，而不是卡住整个脚本
    pgvector_dsn: str = (
        "host=127.0.0.1 port=5434 dbname=postgres user=postgres "
        "password=test123 connect_timeout=5"
    )

    # ---- 日志 ----
    log_level: str = "INFO"
    log_dir: str = "logs"

    # ---- 日志分析：超过该字符数的报错日志会被截断，
    # 防止撑爆 LLM 上下文窗口（context window）----
    max_log_chars: int = 60_000

    # ---- 接口（V2.0）：文件上传上限，防止异常/恶意文件进入解析 ----
    max_upload_bytes: int = 5_000_000

    # ---- 依赖健康检查（V4.5）：MySQL 容器映射到宿主机的地址/端口 ----
    db_health_host: str = "127.0.0.1"
    db_health_port: int = 3307

    # ---- Celery（V5 服务端模式）：本地 exe 默认不用 ----
    celery_broker_url: str = "redis://127.0.0.1:6379/0"
    celery_result_backend: str = "redis://127.0.0.1:6379/1"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",  # 固定读项目根目录的 .env，与启动目录无关
        env_file_encoding="utf-8",
        extra="ignore",  # .env 里多余的变量不报错，向前兼容
    )



@lru_cache
def get_settings() -> Settings:
    """进程内只加载一次配置（lru_cache 缓存），避免反复读文件。"""
    return Settings()
