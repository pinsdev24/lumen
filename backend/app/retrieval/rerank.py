"""Cross-encoder rerankers.

A cross-encoder reads the question and a passage together, so it judges relevance far
better than comparing two independent embeddings, at the cost of one model pass per
candidate. It runs on the top fused candidates only.

The default runs an ONNX model through fastembed (onnxruntime, no PyTorch), so the
backend image stays small. The model downloads on first use and is cached.
"""

import asyncio
from collections.abc import Sequence
from typing import Any


class FastEmbedReranker:
    def __init__(self, model_name: str, cache_dir: str | None = None) -> None:
        self.name = model_name
        self._cache_dir = cache_dir
        self._model: Any = None
        self._lock = asyncio.Lock()

    def _load(self) -> Any:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(model_name=self.name, cache_dir=self._cache_dir)

    async def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        async with self._lock:
            if self._model is None:
                self._model = await asyncio.to_thread(self._load)
        model = self._model
        scores = await asyncio.to_thread(lambda: list(model.rerank(query, list(passages))))
        return [float(s) for s in scores]
