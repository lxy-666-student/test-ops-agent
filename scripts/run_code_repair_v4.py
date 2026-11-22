"""V4.6 代码修复闭环：运行测试 → Agent 读写代码 → 重跑验证。

用法（项目根目录）：
    python scripts/run_code_repair_v4.py --project examples/code_project --tool pytest --test-args -q

安全边界：
- 所有文件操作限定在 --project 目录内；
- 只允许白名单测试工具（pytest/mvn/gradle/cmake/make）。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.agent.code_tools import build_code_registry, run_test_command
from src.test_ops_agent.memory.autowrite import CaseWriter
from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.store import CaseStore
from src.test_ops_agent.platform.agent_runner import CODE_REPAIR_SYSTEM_PROMPT
from src.test_ops_agent.platform.repair_graph import run_repair_graph


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="代码 bug 修复闭环")
    parser.add_argument("--project", required=True, type=Path, help="项目根目录")
    parser.add_argument(
        "--tool",
        default="pytest",
        choices=["pytest", "mvn", "gradle", "cmake", "make"],
        help="测试/构建工具",
    )
    parser.add_argument(
        "--test-args",
        nargs=argparse.REMAINDER,
        default=None,
        help="测试命令参数（放在最后，例如 --test-args -q）",
    )
    parser.add_argument("--no-write", action="store_true", help="只读模式（不允许改文件）")
    args = parser.parse_args(argv)

    project = args.project.resolve()
    if not project.is_dir():
        print(f"❌ 项目目录不存在: {project}")
        return 1

    registry = build_code_registry(project, allow_write=not args.no_write, allow_build=True)

    print("========== 初始测试 ==========")
    initial = run_test_command(args.tool, args.test_args, project)
    print(initial.summary())
    if initial.ok:
        print("\n全部测试通过，无需修复。")
        return 0

    problem = (
        f"项目路径: {project}\n"
        f"测试命令: {' '.join(initial.command)}\n"
        f"测试失败输出（末尾）:\n{initial.output[-2500:]}\n\n"
        "请定位并修复代码 bug，修改后运行测试验证。"
    )

    # 记忆可用时沉淀；不可用不影响修复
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
        print("\n========== Agent 修复 ==========")
        result = run_repair_graph(
            problem,
            verify_fn=lambda: run_test_command(args.tool, args.test_args, project),
            case_writer=writer,
            error_signature=f"代码修复[{project.name}]: {initial.output[-200:]}",
            tool_registry=registry,
            system_prompt=CODE_REPAIR_SYSTEM_PROMPT,
        )

        print(f"\n========== 修复结果：{result.status} ==========")
        print(f"验证: {result.verification_message}")
        print(f"沉淀: {result.persist_result or 'n/a'}")
        if result.agent_round.outcome:
            outcome = result.agent_round.outcome
            print(f"根因: {outcome.root_cause}")
            print(f"修复: {outcome.solution}")
            print(f"证据: {outcome.evidence}")

        return 0 if result.status == "repaired" else 1
    finally:
        for resource in (store, embedder):
            if resource is not None:
                resource.close()


if __name__ == "__main__":
    sys.exit(main())
