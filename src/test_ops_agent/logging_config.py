"""统一的日志配置：全项目只有一个入口配置 Loguru。

规则（ADR-000 铁律之一）：
- print 只允许出现在"给用户看的最终产品输出"里（如诊断报告本身）；
- 任何"给开发者看的状态/调试信息"必须走 Loguru 日志。
"""
import sys
from pathlib import Path

from loguru import logger

_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
)


def setup_logging(level: str = "INFO", log_dir: str = "logs") -> None:
    """初始化日志：终端 + 文件双通道。

    - 终端（stderr）：level 及以上，带颜色，给人实时看；
    - 文件（logs/app_YYYYMMDD.log）：DEBUG 及以上，按 10MB 轮转、保留 7 天，给排障用。
    """
    logger.remove()  # 先清空默认 handler，避免重复输出

    logger.add(sys.stderr, level=level, format=_FORMAT)

    log_path = Path(log_dir) / "app_{time:YYYYMMDD}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger.add(
        str(log_path),
        level="DEBUG",
        format=_FORMAT,
        rotation="10 MB",  # 单文件超过 10MB 自动轮转
        retention="7 days",  # 只保留最近 7 天
        encoding="utf-8",
    )
    logger.debug("日志系统初始化完成，level={}，文件={}", level, log_path)
