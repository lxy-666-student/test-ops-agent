"""Embedding 客户端：把文本映射为高维向量（V4.0）。

设计说明（面试可讲）：
- 与 LLMClient 同源：同一个 base_url（OpenAI 兼容协议）、同一个 API Key、
  同一套选择性重试策略（直接复用 llm.py 的 _should_retry / _log_retry_attempt）。
- 但仍然独立成类：Embedding 是另一条 API（/embeddings），请求形态与生命周期
  都不同，硬塞进 LLMClient 会让"聊天"和"向量化"两种职责耦合。
- 客户端进程内复用：httpx.Client 内部维护连接池，每次调用都新建等于每次重连。
"""
import math
from collections.abc import Sequence

import httpx
import tenacity
from loguru import logger

from ..config import get_settings
from ..llm import _log_retry_attempt, _should_retry


class EmbeddingError(RuntimeError):
    """Embedding 调用失败（重试耗尽 / 响应不合规）。"""


class EmbeddingClient:
    """OpenAI 兼容协议的 Embedding 客户端。"""

    def __init__(self, settings=None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.llm_api_key:
            raise EmbeddingError("未配置 LLM_API_KEY（embedding 与 LLM 共用同一个 Key）")
        self._http = httpx.Client(
            base_url=self._settings.llm_base_url,
            timeout=self._settings.llm_timeout_seconds,
            headers={"Authorization": f"Bearer {self._settings.llm_api_key}"},
        )

    # ---- 资源管理：with 语句自动关闭连接，防止连接泄漏 ----
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "EmbeddingClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        """调用一次 /embeddings，返回与输入顺序严格对应的向量列表。"""
        payload = {
            "model": self._settings.embedding_model,
            "input": texts,
            "dimensions": self._settings.embedding_dimensions,
            "encoding_format": "float",
        }
        resp = self._http.post("embeddings", json=payload)
        # 关键：没有这一行，429/5xx 不会抛异常，tenacity 的重试策略永远不触发
        resp.raise_for_status()
        body = resp.json()

        # 不假设返回顺序等于输入顺序：按每条的 index 排序
        items = sorted(body["data"], key=lambda item: item["index"])
        vectors = [item["embedding"] for item in items]

        # 维度自检：建表维度一旦锁死，这里早报错好过入库时才炸
        expected = self._settings.embedding_dimensions
        for vec in vectors:
            if len(vec) != expected:
                raise EmbeddingError(f"向量维度不符：期望 {expected}，实际 {len(vec)}")

        usage = body.get("usage") or {}
        logger.debug(
            "Embedding 批次完成: {} 条, 消耗 {} tokens",
            len(vectors),
            usage.get("total_tokens", "?"),
        )
        return vectors

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """批量向量化：清洗 → 分批 → 选择性重试。返回顺序与输入严格一致。"""
        cleaned = [text.strip() for text in texts]
        if not cleaned:
            return []
        # 不静默丢弃空文本：向量与案例必须一一对应，错位会让检索结果张冠李戴
        blanks = [i for i, text in enumerate(cleaned) if not text]
        if blanks:
            raise ValueError(f"存在空白文本，索引: {blanks}")

        retryer = tenacity.Retrying(
            retry=tenacity.retry_if_exception(_should_retry),
            wait=tenacity.wait_exponential(multiplier=1, min=1, max=30),
            stop=tenacity.stop_after_attempt(self._settings.llm_max_retries),
            before_sleep=_log_retry_attempt,
        )
        batch_size = self._settings.embedding_batch_size
        vectors: list[list[float]] = []
        for start in range(0, len(cleaned), batch_size):
            batch = cleaned[start : start + batch_size]
            try:
                vectors.extend(retryer(self._embed_batch, batch))
            except tenacity.RetryError as exc:
                # 把第三方异常翻译成自己的业务异常（与 llm.py 同款处理）
                raise EmbeddingError(
                    f"Embedding 第 [{start}:{start + len(batch)}] 批重试耗尽"
                ) from exc
        logger.info("Embedding 完成: {} 条文本 → {} 个向量", len(cleaned), len(vectors))
        return vectors


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """纯 Python 实现余弦相似度（不用 numpy，先理解公式）。

    值域 [-1, 1]：越接近 1 越相似；只比较方向，不受向量长度影响。
    """
    if len(a) != len(b):
        raise ValueError(f"向量维度不一致: {len(a)} vs {len(b)}")
    if not a:
        return 0.0

    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)
