"""V4.0 检索评测：Hit@1 / Hit@3 / MRR + 阈值对比。

用法（项目根目录，使用嵌入式案例库 artifacts/cases.db）：
    python scripts/eval_retrieval_v4.py

设计说明（为什么这样造评测集）：
- 查询由人工用**不同措辞**改写，不从案例文本直接复制，避免"考前念答案"；
- 每条查询给出**可接受的多个标准答案**（库里存在近义案例）；
- 额外包含负样本（库里没有相关案例），用于检查误召回；
- 正负样本各跑"阈值开/关"两遍，量化阈值过滤的作用。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.config import get_settings
from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.retriever import CaseRetriever
from src.test_ops_agent.memory.store import CaseStore

# (查询, 可接受的标准答案 root_cause 集合)
POSITIVE_QUERIES = [
    ("MySQL 容器退出了，连接被拒绝", {"MySQL 容器停止运行"}),
    ("数据库连不上，报 Connection refused 3306", {"MySQL 容器停止运行"}),
    ("Access denied for user root using password YES", {"MySQL 密码错误"}),
    ("数据库登录密码不对，认证失败", {"MySQL 密码错误"}),
    ("启动容器时报 bind address already in use", {"宿主端口 3306 已被本地 MySQL 服务占用", "宿主端口已被本机服务占用，容器端口映射冲突"}),
    ("3306 端口被占用了怎么处理", {"宿主端口 3306 已被本地 MySQL 服务占用", "宿主端口已被本机服务占用，容器端口映射冲突"}),
    ("pip 安装依赖报 from versions none", {"国内网络无法直连 PyPI 官方源，依赖下载失败"}),
    ("requirements.txt 里的包装不上，找不到可用版本", {"国内网络无法直连 PyPI 官方源，依赖下载失败"}),
    ("ImportError attempted relative import with no known parent package", {"直接运行脚本文件导致相对导入失效，模块不属于任何包上下文"}),
    ("直接 python 运行脚本提示没有父包", {"直接运行脚本文件导致相对导入失效，模块不属于任何包上下文"}),
]

# 负样本：库里不应有相关案例，期望返回空
NEGATIVE_QUERIES = [
    "前端页面样式错乱，CSS 布局错位",
    "单元测试断言失败，期望 1 得到 2",
]


def reciprocal_rank(hits, expected: set[str]) -> float:
    """第一个正确答案排名的倒数；没命中返回 0。"""
    for rank, hit in enumerate(hits, start=1):
        if hit.root_cause in expected:
            return 1.0 / rank
    return 0.0


def evaluate(retriever: CaseRetriever, label: str) -> dict:
    hit1 = hit3 = 0
    mrr = 0.0
    avg_returned = 0.0

    print(f"\n========== {label} ==========")
    print(f"{'查询':<44}{'Hit@1':>7}{'Hit@3':>7}{'RR':>7}  返回条数")
    print("-" * 78)

    for query, expected in POSITIVE_QUERIES:
        hits = retriever.retrieve(query)
        h1 = any(hit.root_cause in expected for hit in hits[:1])
        h3 = any(hit.root_cause in expected for hit in hits[:3])
        rr = reciprocal_rank(hits, expected)
        hit1 += h1
        hit3 += h3
        mrr += rr
        avg_returned += len(hits)
        print(f"{query[:42]:<44}{'✓' if h1 else '✗':>7}{'✓' if h3 else '✗':>7}{rr:>7.2f}  {len(hits)}")

    n = len(POSITIVE_QUERIES)
    print("-" * 78)
    print(f"汇总：Hit@1 = {hit1}/{n} ({hit1 / n:.0%}) | Hit@3 = {hit3}/{n} ({hit3 / n:.0%}) | MRR = {mrr / n:.3f}")

    false_positive = 0
    for query in NEGATIVE_QUERIES:
        hits = retriever.retrieve(query)
        if hits:
            false_positive += 1
            print(f"负样本误召回：{query} -> {hits[0].similarity:.3f} {hits[0].root_cause}")
    print(f"负样本误召回：{false_positive}/{len(NEGATIVE_QUERIES)}")

    return {
        "hit1": hit1 / n,
        "hit3": hit3 / n,
        "mrr": mrr / n,
        "avg_returned": avg_returned / n,
        "false_positive": false_positive,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()

    with EmbeddingClient() as embedder, CaseStore() as store:
        on = evaluate(
            CaseRetriever(
                embedder,
                store,
                top_k=settings.retrieval_top_k,
                min_similarity=settings.retrieval_min_similarity,
            ),
            f"阈值开启（min_similarity={settings.retrieval_min_similarity}）",
        )
        off = evaluate(
            CaseRetriever(embedder, store, top_k=settings.retrieval_top_k, min_similarity=-1.0),
            "阈值关闭（min_similarity=-1.0）",
        )

    print("\n========== 阈值对比 ==========")
    print(f"Hit@1: {on['hit1']:.0%} → {off['hit1']:.0%}")
    print(f"Hit@3: {on['hit3']:.0%} → {off['hit3']:.0%}")
    print(f"MRR:   {on['mrr']:.3f} → {off['mrr']:.3f}")
    print(f"平均返回条数: {on['avg_returned']:.1f} → {off['avg_returned']:.1f}")
    print(f"负样本误召回: {on['false_positive']} → {off['false_positive']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
