"""V4.0 对照实验：带记忆 vs 不带记忆的诊断质量。

用法（项目根目录，使用嵌入式案例库 artifacts/cases.db）：
    python scripts/rag_diagnose_v4.py

同一段报错日志跑两次诊断：
  A. 不带记忆（references 为空）
  B. 带记忆（检索 top-3 历史案例注入提示词）
对比根因、置信度与修复建议的具体程度。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.config import get_settings
from src.test_ops_agent.llm import LLMClient
from src.test_ops_agent.memory.embedding import EmbeddingClient
from src.test_ops_agent.memory.retriever import CaseRetriever
from src.test_ops_agent.memory.store import CaseStore

PROBLEM = """
E   psycopg.OperationalError: connection failed:
    Connection refused (127.0.0.1:3306)
E   mysql.connector.errors.DatabaseError: 2003 (HY000): Can't connect to MySQL server on '127.0.0.1'
"""


def show(title: str, result) -> None:
    print(f"\n---------- {title} ----------")
    print(f"类别:   {result.category}")
    print(f"根因:   {result.root_cause}")
    print(f"置信度: {result.confidence:.0%}")
    print("建议:")
    for i, item in enumerate(result.fix_suggestions, start=1):
        print(f"  {i}. {item}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()

    with EmbeddingClient() as embedder, CaseStore() as store, LLMClient() as llm:
        retriever = CaseRetriever(
            embedder,
            store,
            top_k=settings.retrieval_top_k,
            min_similarity=settings.retrieval_min_similarity,
        )
        hits = retriever.retrieve(PROBLEM)
        references = CaseRetriever.format_references(hits)

        print(f"检索到 {len(hits)} 条历史案例：")
        for i, hit in enumerate(hits, start=1):
            print(f"  {i}. [{hit.similarity:.3f}] {hit.root_cause}")

        plain = llm.analyze_log(PROBLEM)
        memorized = llm.analyze_log(PROBLEM, references=references)

    show("A. 不带记忆", plain)
    show("B. 带记忆", memorized)

    print("\n---------- 差异观察 ----------")
    print(f"置信度: 无记忆 {plain.confidence:.0%} → 有记忆 {memorized.confidence:.0%}")
    print("请对比'修复建议'是否更具体（例如直接给出 docker start mysql，而不是泛泛的'检查数据库连接'）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
