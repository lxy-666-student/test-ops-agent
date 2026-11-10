"""案例自动沉淀（V4.0）：把"验证成功"的修复写成新案例。

两道去重：
1. 归一化签名精确匹配（便宜、必做）；
2. 向量相似度 >= 阈值视为语义重复（贵一点，但能抓住换措辞的同一故障）。

设计要点：沉淀失败只记 warning，绝不打断 Agent 主流程。
"""
from loguru import logger

from .embedding import EmbeddingClient
from .schemas import FailureCaseCreate
from .store import CaseStore


class CaseWriter:
    def __init__(
        self,
        embedder: EmbeddingClient,
        store: CaseStore,
        similarity_threshold: float = 0.92,
    ) -> None:
        self._embedder = embedder
        self._store = store
        self._similarity_threshold = similarity_threshold

    def write(self, case: FailureCaseCreate) -> str:
        """写入案例，返回 inserted / duplicate_exact / duplicate_semantic / failed。"""
        try:
            signature = self._store.normalize_signature(case.error_signature)
            if signature in self._store.existing_signatures():
                logger.info("案例已存在（签名精确匹配），跳过沉淀")
                return "duplicate_exact"

            vector = self._embedder.embed_texts([case.error_signature])[0]
            hits = self._store.search_similar(vector, top_k=1, only_successful=False)
            if hits and hits[0].similarity >= self._similarity_threshold:
                logger.info(
                    "案例语义重复（相似度 {:.3f} >= {:.2f}），跳过沉淀",
                    hits[0].similarity,
                    self._similarity_threshold,
                )
                return "duplicate_semantic"

            self._store.insert_case(case, vector)
            return "inserted"
        except Exception as exc:  # noqa: BLE001 —— 沉淀是增强项，不能影响主流程
            logger.warning("案例沉淀失败（不影响 Agent 结果）: {}", exc)
            return "failed"
