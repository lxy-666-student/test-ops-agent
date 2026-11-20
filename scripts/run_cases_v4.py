"""V4.5 平台 CLI：执行 YAML 接口用例。

用法（项目根目录）：
    python scripts/run_cases_v4.py --file examples/api_cases.yaml
    python scripts/run_cases_v4.py --file examples/api_cases.yaml --base-url http://127.0.0.1:8123

退出码：0 = 全部通过；1 = 有失败或输入有误
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.platform.case_loader import load_case_file
from src.test_ops_agent.platform.runner import run_cases


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="接口用例执行器（YAML）")
    parser.add_argument("--file", required=True, type=Path, help="YAML 用例文件路径")
    parser.add_argument("--base-url", default=None, help="覆盖用例文件里的 base_url")
    args = parser.parse_args(argv)

    try:
        case_file = load_case_file(args.file)
    except ValueError as exc:
        print(f"❌ {exc}")
        return 1

    # 命令行参数优先于 YAML 里的 environment
    env = dict(case_file.environment)
    if args.base_url:
        env["base_url"] = args.base_url
    if "base_url" not in env:
        print("❌ 缺少 base_url：请在 YAML 的 environment 中配置，或使用 --base-url")
        return 1

    run = run_cases(case_file.cases, env)

    print(f"\n========== 执行结果：{run.summary()} ==========")
    for item in run.results:
        mark = "✅" if item.passed else "❌"
        print(
            f"{mark} [{item.case_id}] {item.name}  "
            f"状态码={item.status_code}  耗时={item.elapsed_ms}ms"
        )
        for check in item.failed_checks:
            print(f"     - {check}")
        if item.error_message:
            print(f"     - {item.error_message}")

    return 0 if run.ok else 1


if __name__ == "__main__":
    sys.exit(main())
