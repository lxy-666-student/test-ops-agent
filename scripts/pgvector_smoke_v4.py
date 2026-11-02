"""V4.0 冒烟测试：建表 → 插入案例 → 相似度检索。

用法（项目根目录，需先启动 pgvector 容器）：
    docker run -d --name pgvector -e POSTGRES_PASSWORD=test123 -p 5434:5432 pgvector/pgvector:pg16
    python scripts/pgvector_smoke_v4.py

验收标准：查询"容器好像停了"时，top1 必须是"MySQL 容器停止运行"那条案例。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.schemas import FailureCaseCreate
from src.test_ops_agent.memory.store import CaseStore

CASES = [
    FailureCaseCreate(
        error_signature="Connection refused: mysql 容器状态 exited，端口 3306 无法连接",
        category="环境问题",
        root_cause="MySQL 容器停止运行",
        solution="docker restart mysql（或 docker start mysql）后重新验证连接",
        outcome="success",
        source="manual",
    ),
    FailureCaseCreate(
        error_signature="Access denied for user 'root'@'localhost' (using password: YES)",
        category="配置错误",
        root_cause="MySQL 密码错误",
        solution="核对 .env 中的数据库密码，与容器启动时的 MYSQL_ROOT_PASSWORD 保持一致",
        outcome="success",
        source="manual",
    ),
    FailureCaseCreate(
        error_signature="bind: address already in use，端口被占用",
        category="环境问题",
        root_cause="宿主端口 3306 已被本地 MySQL 服务占用",
        solution="修改容器端口映射为 3307:3306，或停止本机 MySQL 服务",
        outcome="success",
        source="manual",
    ),
]

QUERY = "测试环境连接 MySQL 被拒绝，容器好像停了"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    with EmbeddingClient() as embedder, CaseStore() as store:
        store.init_schema()
        print(f"表就绪，当前案例数: {store.count()}")

        if store.count() == 0:
            vectors = embedder.embed_texts([case.error_signature for case in CASES])
            for case, vector in zip(CASES, vectors):
                store.insert_case(case, vector)
            print(f"已插入 {len(CASES)} 条示例案例")
        else:
            print("表内已有数据，跳过插入（复用已有案例）")

        query_vector = embedder.embed_texts([QUERY])[0]
        hits = store.search_similar(query_vector, top_k=3)

    print(f"\n查询：{QUERY}\n")
    print("检索结果（只召回执行成功的案例）：")
    for rank, hit in enumerate(hits, start=1):
        print(f"  top{rank}  相似度 {hit.similarity:.3f}  [{hit.category}] {hit.root_cause}")
        print(f"         解决方案: {hit.solution}")

    if not hits:
        print("❌ 没有检索到任何案例")
        return 1
    if hits[0].root_cause != "MySQL 容器停止运行":
        print(f"\n❌ 断言失败：top1 应为「MySQL 容器停止运行」，实际是「{hits[0].root_cause}」")
        return 1
    print("\n✅ 断言通过：top1 是「MySQL 容器停止运行」")
    return 0


if __name__ == "__main__":
    sys.exit(main())
