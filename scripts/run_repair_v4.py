"""V4.5 平台修复闭环演示：跑用例 → 分组评估 → Agent 修复 → 重跑验证 → 沉淀。

用法（项目根目录）：
    python scripts/run_repair_v4.py --file examples/api_cases.yaml \
        --env-hint "MySQL 容器名为 mysql，映射到宿主端口 3307"

前置条件：
- FastAPI 服务已启动（127.0.0.1:8123）
- Docker 运行中；MySQL 容器可能处于 stopped 状态（这就是故障）
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.memory.autowrite import CaseWriter
from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.store import CaseStore
from src.test_ops_agent.platform.case_loader import load_case_file
from src.test_ops_agent.platform.repair_service import RepairService


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="测试平台修复闭环")
    parser.add_argument("--file", required=True, type=Path, help="YAML 用例文件")
    parser.add_argument("--base-url", default=None, help="覆盖 environment.base_url")
    parser.add_argument("--env-hint", default="", help="给 Agent 的环境提示（容器名/端口）")
    parser.add_argument(
        "--case-id", action="append", default=[], help="只修复指定用例（可重复）"
    )
    parser.add_argument("--no-repair", action="store_true", help="只跑用例，不触发修复")
    args = parser.parse_args(argv)

    try:
        case_file = load_case_file(args.file)
    except ValueError as exc:
        print(f"❌ {exc}")
        return 1

    env = dict(case_file.environment)
    if args.base_url:
        env["base_url"] = args.base_url
    if "base_url" not in env:
        print("❌ 缺少 base_url：请在 YAML 的 environment 中配置，或使用 --base-url")
        return 1

    # 记忆可用时才沉淀；不可用不影响修复
    embedder = store = None
    writer = None
    try:
        embedder = EmbeddingClient()
        store = CaseStore()
        store.init_schema()
        writer = CaseWriter(embedder, store)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ 长期记忆不可用，本次跳过沉淀: {exc}")

    try:
        service = RepairService(case_writer=writer)
        run_id, run = service.start_run(case_file.cases, env)
        print(f"\n========== 运行结果：{run.summary()}（run_id={run_id}）==========")
        for item in run.results:
            mark = "✅" if item.passed else "❌"
            print(f"{mark} [{item.case_id}] {item.name} 状态码={item.status_code}")

        groups = service.build_groups(run)
        if not groups:
            print("\n全部用例通过，无需修复。")
            return 0

        print("\n========== 失败分组与修复评估 ==========")
        for group in groups:
            print(
                f"[{group.group_id}] {group.error_type} | "
                f"{group.fixability} | {group.fixability_reason}"
            )
            for detail in group.cases:
                print(f"    - {detail.case_id}: {detail.actual}")

        if args.no_repair:
            return 1

        print("\n========== 开始修复 ==========")
        results = service.repair(
            run_id,
            case_ids=args.case_id or None,
            env_hint=args.env_hint,
        )

        print("\n========== 修复结果 ==========")
        for result in results:
            print(
                f"[{result.group_id}] {result.status} | "
                f"用例={','.join(result.case_ids)} | {result.message}"
            )
            if result.outcome:
                print(f"    根因: {result.outcome.root_cause}")
                print(f"    修复: {result.outcome.solution}")
                print(f"    证据: {result.outcome.evidence}")
            if result.verification_message:
                print(f"    验证: {result.verification_message}")

        return 0 if all(result.status == "repaired" for result in results) else 1
    finally:
        for resource in (store, embedder):
            if resource is not None:
                resource.close()


if __name__ == "__main__":
    sys.exit(main())
