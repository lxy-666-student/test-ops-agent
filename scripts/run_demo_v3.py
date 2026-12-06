"""V3.0 一键演示：五幕剧——故障注入 → Agent 自愈 → MTTR 指标。

用法（项目根目录）：
    python scripts/run_demo_v3.py

五幕剧：
    1. 确保 MySQL 容器在跑（不存在则创建；首次需已拉取 mysql:8.0 镜像）
    2. 故障注入：stop mysql，断言状态 exited
    3. 计时开始 → LangGraph 版 Agent 接管 → 计时结束
    4. 断言 mysql 恢复 running（自愈铁证）
    5. 输出指标：MTTR（修复耗时）+ 迭代轮数 + 最终结论

退出码：0 = 自愈成功；1 = 任一环节失败
技术要点：容器操作全部走 docker SDK（编程式管理），不走 docker CLI —— 这是 V3 的卖点。
"""
import sys
import time
from pathlib import Path

import docker
from docker.errors import ImageNotFound, NotFound
from loguru import logger

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.agent.graph import VerifyResult, build_graph, initial_state
from src.test_ops_agent.agent.tools import container_is_running
from src.test_ops_agent.memory.autowrite import CaseWriter
from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.store import CaseStore

CONTAINER_NAME = "mysql"
IMAGE = "mysql:8.0"
PROBLEM = "测试环境连接 MySQL 被拒绝，请排查修复"


def verify_mysql() -> VerifyResult:
    """V3 演示的验证器：查容器真实状态。图本身不依赖 Docker。"""
    ok, evidence = container_is_running(CONTAINER_NAME)
    return VerifyResult(ok=ok, message=evidence)


def ensure_image(client) -> None:
    """确保 mysql:8.0 镜像在本地（没有则拉取，国内需先配镜像加速器）。"""
    try:
        client.images.get(IMAGE)
    except ImageNotFound:
        logger.info("本地没有 {} 镜像，开始拉取...", IMAGE)
        client.images.pull(IMAGE)


def start_container(client) -> None:
    """第 1 幕：重建一个干净的 mysql 容器，模拟"环境就绪"。"""
    try:
        old = client.containers.get(CONTAINER_NAME)
        old.remove(force=True)
        logger.info("已清理旧容器 {}", CONTAINER_NAME)
    except NotFound:
        pass
    client.containers.run(
        IMAGE,
        name=CONTAINER_NAME,
        detach=True,
        environment={"MYSQL_ROOT_PASSWORD": "test123"},
        ports={"3306/tcp": 3307},  # 宿主 3307：本机 3306 已被本地 MySQL 占用
    )
    # 轮询日志等待 MySQL 真正就绪（最多 90 秒），避免固定 sleep 的脆弱
    for _ in range(30):
        try:
            logs = (
                client.containers.get(CONTAINER_NAME)
                .logs(tail=20)
                .decode("utf-8", errors="replace")
            )
            if "ready for connections" in logs:
                logger.info("MySQL 已就绪")
                return
        except NotFound:
            pass
        time.sleep(3)
    raise RuntimeError("MySQL 90 秒内未就绪，请检查容器日志")


def stop_container(client) -> None:
    """第 2 幕：故障注入（故意停掉容器）。"""
    container = client.containers.get(CONTAINER_NAME)
    container.stop()
    container.reload()
    logger.info("故障注入完成：{} 当前状态 = {}", CONTAINER_NAME, container.status)
    if container.status != "exited":
        raise RuntimeError(f"故障注入失败：容器状态是 {container.status} 而不是 exited")


def is_running(client) -> bool:
    try:
        container = client.containers.get(CONTAINER_NAME)
        container.reload()
        return container.status == "running"
    except NotFound:
        return False


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 控制台中文输出防乱码
    docker_client = docker.from_env()
    ensure_image(docker_client)

    start_container(docker_client)          # 第 1 幕
    stop_container(docker_client)           # 第 2 幕
    if is_running(docker_client):
        logger.info("容器仍在运行，无需诊断")
        return 0

    # 第 3 幕：Agent 接管（计时）；长期记忆可用时，自愈成功会自动沉淀案例
    logger.info("===== Agent 接管，开始计时 =====")
    embedder = store = None
    writer = None
    try:
        embedder = EmbeddingClient()
        store = CaseStore()
        store.init_schema()
        writer = CaseWriter(embedder, store)
    except Exception as exc:  # noqa: BLE001 —— 记忆不可用不影响自愈演示
        logger.warning("长期记忆不可用，本次演示跳过自动沉淀: {}", exc)

    try:
        started = time.perf_counter()
        graph = build_graph(case_writer=writer, verify_fn=verify_mysql)
        result = graph.invoke(initial_state(PROBLEM))
        elapsed = time.perf_counter() - started
    finally:
        for resource in (store, embedder):
            if resource is not None:
                resource.close()

    # 第 4 幕：验证自愈（铁证）
    if not is_running(docker_client):
        logger.error("Agent 未能恢复容器，自愈失败")
        return 1

    # 第 5 幕：指标（原生 Function Calling 下，结论在 finish 的 arguments 里）
    verification = result.get("verification", {})
    logger.info("===== 自愈成功 =====")
    print(
        f"\n[指标] MTTR = {elapsed:.1f}s | 迭代 {result['iteration']} 轮 "
        f"| 容器状态: running | 沉淀: {result.get('persist_result', 'n/a')}"
    )
    print(f"[事实核查] {verification.get('evidence', 'n/a')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
