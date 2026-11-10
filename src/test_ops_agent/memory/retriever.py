"""案例检索器（V4.0）：把"查相似案例"包装成一个可复用的能力。

设计要点：
- 优雅降级：任何异常都返回空列表，诊断不因记忆故障而失败；
- 格式化职责内聚：检索结果怎么变成 prompt 文本，只在这里实现一次。
"""
from loguru import logger

from .embedding import EmbeddingClient
from .schemas import FailureCaseHit
from .store import CaseStore


class CaseRetriever:
    def __init__(
        self,
        embedder: EmbeddingClient,
        store: CaseStore,
        top_k: int = 3,
        min_similarity: float = 0.5,
    ) -> None:
        self._embedder = embedder
        self._store = store
        self._top_k = top_k
        self._min_similarity = min_similarity

    def retrieve(self, query: str, top_k: int | None = None) -> list[FailureCaseHit]:
        """检索相似案例；失败或无足够相关的案例时返回空列表。"""
        if not query.strip():
            return []
        try:
            # embed_texts 接收"文本列表"，必须包成列表再取第 0 个向量
            vector = self._embedder.embed_texts([query])[0]
            hits = self._store.search_similar(vector, top_k=top_k or self._top_k)
        except Exception as exc:  # noqa: BLE001 —— 记忆是增强项，不能拖垮诊断
            logger.warning("记忆检索失败，跳过参考资料: {}", exc)
            return []

        # 相似度下限过滤：top-k 总会返回结果，但"最相似的 3 条"也可能全都不相关。
        # 宁可没有参考资料，也不要用无关案例干扰诊断。
        relevant = [hit for hit in hits if hit.similarity >= self._min_similarity]
        if len(relevant) < len(hits):
            logger.debug(
                "过滤掉 {} 条低相似度案例（阈值 {:.2f}）",
                len(hits) - len(relevant),
                self._min_similarity,
            )
        return relevant

    @staticmethod
    def format_references(hits: list[FailureCaseHit]) -> str:
        """把检索结果格式化为 prompt 中的"参考资料"段落（纯函数，无副作用）。"""
        if not hits:
            return ""
        blocks = []
        for i, hit in enumerate(hits, start=1):
            blocks.append(
                f"[参考资料 {i}] 相似度 {hit.similarity:.2f} | 类别: {hit.category}\n"
                f"根因: {hit.root_cause}\n"
                f"解决方案: {hit.solution}"
            )
        return "\n\n".join(blocks)
