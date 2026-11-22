"""V4.7 代码修复会话：支持多轮追问。

首次运行：
    python scripts/run_code_repair_v4.py --project examples/code_project --tool pytest

继续修改（同一个会话）：
    python scripts/run_code_repair_v4.py --project examples/code_project --tool pytest \
        --session-id sess_xxx --message "不要改函数签名，换一种实现"

注意：--test-args 使用 REMAINDER，必须放在命令行最后。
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
from src.test_ops_agent.platform.session_models import SessionContext
from src.test_ops_agent.platform.session_service import SessionService
from src.test_ops_agent.platform.session_store import SessionStore


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="代码 bug 修复会话（支持多轮）")
    parser.add_argument("--project", required=True, type=Path, help="项目根目录")
    parser.add_argument(
        "--tool",
        default="pytest",
        choices=["pytest", "mvn", "gradle", "cmake", "make"],
        help="测试/构建工具",
    )
    parser.add_argument("--db", type=Path, default=ROOT / "artifacts" / "sessions.db", help="会话数据库")
    parser.add_argument("--session-id", default=None, help="继续已有会话")
    parser.add_argument("--message", default=None, help="本轮用户指令（例如继续修改的要求）")
    parser.add_argument("--no-write", action="store_true", help="只读模式")
    parser.add_argument(
        "--test-args",
        nargs=argparse.REMAINDER,
        default=None,
        help="测试命令参数（必须放在最后，例如 --test-args -q）",
    )
    args = parser.parse_args(argv)

    project = args.project.resolve()
    if not project.is_dir():
        print(f"❌ 项目目录不存在: {project}")
        return 1

    registry = build_code_registry(project, allow_write=not args.no_write, allow_build=True)

    print("========== 当前测试状态 ==========")
    initial = run_test_command(args.tool, args.test_args, project)
    print(initial.summary())
    if initial.ok and not args.message:
        print("\n全部测试通过，无需修复。")
        return 0

    # 本轮用户问题：用户指令优先；否则由测试失败信息生成
    if args.message:
        user_question = (
            f"{args.message}\n\n"
            f"当前测试输出（末尾）:\n{initial.output[-2000:]}"
        )
    else:
        user_question = (
            f"测试失败，请定位并修复代码 bug。\n"
            f"测试命令: {' '.join(initial.command)}\n"
            f"输出（末尾）:\n{initial.output[-2500:]}"
        )

    store = SessionStore(args.db)
    service = SessionService(store)

    if args.session_id:
        session = store.get(args.session_id)
        context = session.context.model_copy(
            update={
                "project_root": str(project),
                "test_tool": args.tool,
                "test_args": args.test_args or [],
            }
        )
        store.update_context(session.id, context)
    else:
        session = service.create(
            f"代码修复 {project.name}",
            SessionContext(
                project_root=str(project),
                test_tool=args.tool,
                test_args=args.test_args or [],
            ),
        )

    # 记忆可用时沉淀；不可用不影响修复
    embedder = store_memory = None
    writer = None
    try:
        embedder = EmbeddingClient()
        store_memory = CaseStore()
        store_memory.init_schema()
        writer = CaseWriter(embedder, store_memory)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ 长期记忆不可用，本次跳过沉淀: {exc}")

    try:
        print(f"\n========== Agent 修复（会话 {session.id}）==========")
        session, result = service.run_round(
            session.id,
            user_question,
            system_prompt=CODE_REPAIR_SYSTEM_PROMPT,
            verify_fn=lambda: run_test_command(args.tool, args.test_args, project),
            tool_registry=registry,
            case_writer=writer,
            error_signature=f"代码修复[{project.name}]: {initial.output[-200:]}",
        )

        print(f"\n========== 修复结果：{result.status} ==========")
        print(f"会话 ID: {session.id}（共 {len(session.rounds)} 轮）")
        print(f"验证: {result.verification_message}")
        print(f"沉淀: {result.persist_result or 'n/a'}")
        if result.agent_round.outcome:
            outcome = result.agent_round.outcome
            print(f"根因: {outcome.root_cause}")
            print(f"修复: {outcome.solution}")
            print(f"证据: {outcome.evidence}")

        print(
            "\n继续修改:\n"
            f"  python scripts/run_code_repair_v4.py --project {project} --tool {args.tool} "
            f'--session-id {session.id} --message "你的修改要求"'
        )
        return 0 if result.status == "repaired" else 1
    finally:
        for resource in (store_memory, embedder):
            if resource is not None:
                resource.close()


if __name__ == "__main__":
    sys.exit(main())
