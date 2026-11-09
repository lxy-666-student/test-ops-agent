"""V4.0 案例入库 CLI。

用法（项目根目录）：
    python scripts/ingest_cases_v4.py
    python scripts/ingest_cases_v4.py --dir data/cases

退出码：0 = 全部成功；1 = 有失败或目录不存在
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.ingest import ingest_cases
from src.test_ops_agent.memory.store import CaseStore


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="故障案例批量入库（幂等）")
    parser.add_argument(
        "--dir", type=Path, default=ROOT / "data" / "cases", help="案例目录（默认 data/cases）"
    )
    args = parser.parse_args(argv)

    if not args.dir.is_dir():
        print(f"❌ 案例目录不存在: {args.dir}")
        return 1

    with EmbeddingClient() as embedder, CaseStore() as store:
        report = ingest_cases(args.dir, store, embedder)

    print("\n========== 入库汇总 ==========")
    print(f"文件总数: {report.total_files}")
    print(f"成功入库: {report.inserted}")
    print(f"跳过重复: {report.skipped_duplicates}")
    print(f"失败:     {len(report.failed)}")
    for item in report.failed:
        print(f"  - {item}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
