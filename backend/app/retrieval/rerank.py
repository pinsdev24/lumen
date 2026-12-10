"""Cross-encoder rerankers.

A cross-encoder reads the question and a passage together, so it judges relevance far
better than comparing two independent embeddings, at the cost of one model pass per
candidate. It runs on the top fused candidates only.

The default runs an ONNX model through fastembed (onnxruntime, no PyTorch), so the
backend image stays small. The model downloads on first use and is cached; the worker
starts that download at startup so the first question does not wait for it.
"""

import asyncio
import logging
import time
from collections.abc import Sequence
from typing import Any

logger = logging.getLogger(__name__)

# After a failed load (offline, blocked download) further questions fail fast for this
# long instead of retrying the download each time, then one load is tried again.
RETRY_AFTER_SECONDS = 300.0


class RerankerUnavailable(RuntimeError):
    """The reranker model could not be loaded recently; retrieval falls back to fused order."""

    pass


# Passages scored per ONNX call. fastembed's default (64) scores all candidates at once,
# which doubled the reranker's memory for no gain in speed.
RERANK_BATCH = 8


class FastEmbedReranker:
    """A cross-encoder run by fastembed on the CPU, loaded lazily and shared by every job."""

    def __init__(self, model_name: str, cache_dir: str | None = None) -> None:
        self.name = model_name
        self._cache_dir = cache_dir
        self._model: Any = None
        self._failure: tuple[float, str] | None = None
        self._lock = asyncio.Lock()

    def _load(self) -> Any:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(model_name=self.name, cache_dir=self._cache_dir)

    async def _ensure_loaded(self) -> Any:
        async with self._lock:
            if self._model is not None:
                return self._model
            if self._failure and time.monotonic() - self._failure[0] < RETRY_AFTER_SECONDS:
                raise RerankerUnavailable(self._failure[1])
            try:
                self._model = await asyncio.to_thread(self._load)
            except Exception as exc:
                message = f"could not load {self.name}: {exc}"
                self._failure = (time.monotonic(), message)
                raise RerankerUnavailable(message) from exc
            self._failure = None
            return self._model

    async def warm_up(self) -> None:
        try:
            await self._ensure_loaded()
            logger.info("reranker %s ready", self.name)
        except RerankerUnavailable as exc:
            logger.warning("reranker unavailable, answers will use the fused order: %s", exc)

    async def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        model = await self._ensure_loaded()
        scores = await asyncio.to_thread(
            lambda: list(model.rerank(query, list(passages), batch_size=RERANK_BATCH))
        )
        return [float(s) for s in scores]
