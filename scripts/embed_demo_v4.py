"""V4.0 第一个实验：亲眼看见"文字变成向量"。

用法（项目根目录）：
    python scripts/embed_demo_v4.py

输出 6×6 余弦相似度矩阵 + 关键结论行的解读。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.test_ops_agent.memory.embedding import EmbeddingClient, cosine_similarity

SENTENCES = [
    "MySQL 容器停止运行",
    "mysql container exited",
    "数据库连接被拒绝",
    "MySQL 密码错误",
    "前端页面加载很慢",
    "今天天气不错",
]

# 想看的对比组：(行, 列)
KEY_PAIRS = [
    (0, 1, "跨语言、字面零重叠，但语义相同"),
    (0, 2, "因果相关：容器挂了 → 连不上"),
    (0, 3, "同属 MySQL 故障，但根因不同"),
    (0, 4, "完全不同的系统层"),
    (0, 5, "完全无关"),
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    print("正在调用 DashScope Embedding 接口...")
    with EmbeddingClient() as client:
        vectors = client.embed_texts(SENTENCES)

    print(f"\n获得 {len(vectors)} 个向量，每个 {len(vectors[0])} 维\n")

    labels = [f"[{i}] {s}" for i, s in enumerate(SENTENCES)]
    width = 8
    print("相似度矩阵".ljust(16) + "".join(f"[{i}]".rjust(width) for i in range(len(SENTENCES))))
    for i, label in enumerate(labels):
        row = "".join(f"{cosine_similarity(vectors[i], vectors[j]):>{width}.3f}"
                      for j in range(len(SENTENCES)))
        print(label.ljust(16) + row)

    print("\n关键对比：")
    for row, col, note in KEY_PAIRS:
        score = cosine_similarity(vectors[row], vectors[col])
        print(f"  [{row}] vs [{col}] = {score:+.3f}  {note}")

    # 检索时真正会发生的事：按相似度排序取 top-3
    print("\n以 [0] 为查询，检索到的 top-3（V4-U5 的真实形态）：")
    scores = [
        (i, cosine_similarity(vectors[0], vectors[i]))
        for i in range(1, len(SENTENCES))
    ]
    for rank, (idx, score) in enumerate(sorted(scores, key=lambda x: -x[1])[:3], start=1):
        print(f"  top{rank}: [{idx}] {SENTENCES[idx]}  ({score:.3f})")

    print("\n两个必须记住的观察：")
    print("  1. 无关句子的基线并不低（本例 ~0.3+）——所以不能用绝对阈值判断'像不像'，")
    print("     只能用相对排序取 top-k。绝对阈值换模型/换语言就失效。")
    print("  2. 相似度排名不总符合人类直觉（本例 [3] 略高于 [2]）。")
    print("     RAG 的质量必须用真实数据校准，不能靠想象。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
