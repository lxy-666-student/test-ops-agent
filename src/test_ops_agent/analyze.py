"""V1.0 命令行入口：日志分析助手（Log Analysis CLI）。

用法（在项目根目录执行）：
    python -m src.test_ops_agent.analyze artifacts/error.log --output artifacts/diagnosis.json

退出码约定：0=成功；1=业务错误（文件不存在 / LLM 调用失败等）；2=参数错误。
调用方（比如 V2.0 的 FastAPI 服务）可以依赖退出码做自动化判断。
"""
import argparse
import json
import sys
import time
from pathlib import Path

from loguru import logger

from .config import get_settings
from .llm import LLMClient, LLMError
from .logging_config import setup_logging
from .models import DiagnosisResult


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pytest 报错日志分析助手（V1.0）")
    parser.add_argument("log_file", help="Pytest 报错日志文件路径，例如 artifacts/error.log")
    parser.add_argument(
        "--output",
        default="artifacts/diagnosis.json",
        help="诊断结果的 JSON 输出路径（默认 artifacts/diagnosis.json）",
    )
    return parser


def print_report(result: DiagnosisResult) -> None:
    """产品输出（给用户看的最终结果）——这里是 print 的合法使用场景。"""
    print("\n========== 诊断报告 ==========")
    print(f"[故障类别] {result.category}")
    print(f"[根因]     {result.root_cause}")
    if result.affected_code_hint:
        print(f"[代码位置] {result.affected_code_hint}")
    print("[修复建议]")
    for i, suggestion in enumerate(result.fix_suggestions, start=1):
        print(f"  {i}. {suggestion}")
    print(f"[置信度]   {result.confidence:.0%}")
    print("==============================")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_dir)

    # fail-fast：API Key 没配就直接退出，别等到请求发出去才发现
    if not settings.llm_api_key:
        logger.error("未配置 LLM_API_KEY：请复制 .env.example 为 .env 并填入你的 API Key")
        return 1

    # 读取日志（errors="replace"：文件编码损坏时不崩，替换坏字符继续读）
    log_file = Path(args.log_file)
    if not log_file.exists():
        logger.error("日志文件不存在：{}", log_file)
        return 1
    log_content = log_file.read_text(encoding="utf-8", errors="replace")

    # 上下文窗口保护：超长日志截断，防止请求被 LLM 拒绝
    if len(log_content) > settings.max_log_chars:
        logger.warning(
            "日志长度 {} 字符超过上限 {}，已截断（防止超出 LLM 上下文窗口）",
            len(log_content),
            settings.max_log_chars,
        )
        log_content = log_content[: settings.max_log_chars]

    # 调用 LLM（网络重试在 LLMClient 内部自动完成）
    started = time.perf_counter()
    try:
        with LLMClient(settings) as client:
            result = client.analyze_log(log_content)
    except LLMError as exc:
        logger.error("诊断失败：{}", exc)
        return 1
    elapsed = time.perf_counter() - started
    logger.info(
        "诊断完成，耗时 {:.2f} 秒，类别={}，置信度={:.2f}",
        elapsed,
        result.category,
        result.confidence,
    )

    # 输出：终端给人看 + JSON 落盘给程序用（两个消费方，两种格式）
    print_report(result)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("结构化结果已写入 {}", output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
