"""V2.0 一键演示：生成 JUnit XML -> 启动 FastAPI -> 上传诊断 -> 清理。

用法（项目根目录）：
    python scripts/run_demo_v2.py            # 诊断后服务保持运行，回车结束（可开浏览器体验前端）
    python scripts/run_demo_v2.py --auto-exit  # 诊断完自动关闭服务（脚本/CI 用）

五幕剧（就是你未来"灾难恢复"演示视频的骨架）：
    1. pytest 跑故障注入套件，生成 JUnit XML（预期失败）
    2. 后台启动 FastAPI 服务（日志落盘 artifacts/uvicorn.log）
    3. 轮询 /health 直到服务就绪
    4. POST /diagnose 上传 XML，拿到结构化诊断结果
    5. 关闭服务、释放端口
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "artifacts"
PORT = 8123
BASE_URL = f"http://127.0.0.1:{PORT}"
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    auto_exit = "--auto-exit" in sys.argv
    ARTIFACTS.mkdir(exist_ok=True)
    junit_xml = ARTIFACTS / "pytest.xml"

    # 第 1 幕：生成 JUnit XML 报告（预期失败）
    # 注意：JUnit XML 由 pytest 自己写盘（--junitxml 指定路径），
    # 控制台输出必须重定向到**另一个**文件——两个写入方写同一个文件
    # 会互相覆盖，产出损坏的 XML（V2.0 E2E 验证时真实踩过的坑）。
    junit_xml.unlink(missing_ok=True)  # 先清掉旧报告，防止 pytest 没写时上传脏数据
    with open(ARTIFACTS / "pytest_run.log", "w", encoding="utf-8") as f:
        rc1 = subprocess.call(
            [
                sys.executable, "-m", "pytest", "tests/fault_injection", "-q",
                f"--junitxml={junit_xml}",
            ],
            cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=CHILD_ENV,
        )
    print(f"[第1幕] pytest 退出码 = {rc1}（1=预期失败），报告已生成: {junit_xml}", flush=True)

    # 第 2 幕：后台启动服务
    server_log = open(ARTIFACTS / "uvicorn.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "src.test_ops_agent.app:app",
            "--port", str(PORT), "--log-level", "warning",
        ],
        cwd=ROOT, env=CHILD_ENV, stdout=server_log, stderr=subprocess.STDOUT,
    )
    try:
        # 第 3 幕：轮询健康检查（最多 20 秒；校验 service 字段，防止误连别的服务）
        ready = False
        for _ in range(40):
            try:
                resp = httpx.get(f"{BASE_URL}/health", timeout=1)
                if resp.status_code == 200 and resp.json().get("service") == "test-ops-agent":
                    ready = True
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        if not ready:
            print("[失败] 服务启动超时，请检查 artifacts/uvicorn.log", flush=True)
            return 1
        print(f"[第2幕] 服务已就绪: {BASE_URL}/health", flush=True)

        # 第 4 幕：上传 JUnit XML 诊断
        with open(junit_xml, "rb") as f:
            resp = httpx.post(
                f"{BASE_URL}/diagnose",
                files={"file": ("pytest.xml", f, "application/xml")},
                timeout=120,
            )
        print(f"[第3幕] POST /diagnose -> HTTP {resp.status_code}，网络耗时 {resp.elapsed.total_seconds():.2f}s", flush=True)
        if resp.status_code != 200:
            print("响应体:", resp.text, flush=True)
            return 1

        data = resp.json()
        diag = data["diagnosis"]
        print("\n========== 诊断报告（来自 /diagnose 接口）==========")
        print(f"[失败用例数] {data['failed_case_count']}")
        print(f"[故障类别]   {diag['category']}")
        print(f"[根因]       {diag['root_cause']}")
        if diag.get("affected_code_hint"):
            print(f"[代码位置]   {diag['affected_code_hint']}")
        print("[修复建议]")
        for i, s in enumerate(diag["fix_suggestions"], start=1):
            print(f"  {i}. {s}")
        print(f"[置信度]     {diag['confidence']:.0%}")
        print(f"[服务端耗时] {data['processing_time_ms']} ms | 模型: {data['model']}")
        print("===================================================")

        if not auto_exit:
            print(f"\n服务仍在运行：打开浏览器访问 {BASE_URL} 体验前端")
            try:
                input("按回车键结束演示并关闭服务... ")
            except EOFError:
                pass
    finally:
        # 第 5 幕：清理（先礼后兵：terminate 等 10 秒，不行就 kill）
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        server_log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
