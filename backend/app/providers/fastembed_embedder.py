"""Embeddings on the CPU through fastembed (ONNX Runtime, no PyTorch, no server).

An alternative to Ollama for machines or hosts without it: the hosted demo, and the CI
eval gate. The default model is nomic-embed-text v1.5 (quantised, about 130 MB), the
same model Ollama serves by default, so both produce 768-dimensional vectors that fit
the same index.
"""

import asyncio
from collections.abc import Sequence
from typing import Any

from app.providers.base import EmbeddingError


class FastEmbedEmbedder:
    """Embeddings computed in-process on the CPU with fastembed (ONNX). No server needed."""

    def __init__(
        self,
        model: str,
        dimensions: int,
        *,
        cache_dir: str | None = None,
        batch_size: int = 32,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self.batch_size = batch_size
        self._cache_dir = cache_dir
        self._model: Any = None
        self._lock = asyncio.Lock()

    def _load(self) -> Any:
        from fastembed import TextEmbedding

        return TextEmbedding(model_name=self.model, cache_dir=self._cache_dir)

    async def _ensure_loaded(self) -> Any:
        async with self._lock:
            if self._model is None:
                try:
                    self._model = await asyncio.to_thread(self._load)
                except Exception as exc:
                    raise EmbeddingError(f"Could not load {self.model}: {exc}") from exc
            return self._model

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = await self._ensure_loaded()

        def run() -> list[list[float]]:
            vectors = [v.tolist() for v in model.embed(list(texts), batch_size=self.batch_size)]
            return vectors

        vectors = await asyncio.to_thread(run)
        if vectors and len(vectors[0]) != self.dimensions:
            raise EmbeddingError(
                f"{self.model} returns {len(vectors[0])} dimensions; the index expects "
                f"{self.dimensions} (EMBEDDING_DIMENSIONS)."
            )
        return vectors

    async def aclose(self) -> None:
        return None
