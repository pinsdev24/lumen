"""Ollama implementations of the provider protocols."""

from collections.abc import Sequence

import httpx


class EmbeddingError(RuntimeError):
    pass


class OllamaEmbedder:
    """Embeddings from a local Ollama server (POST /api/embed)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        dimensions: int,
        *,
        batch_size: int = 32,
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self.batch_size = batch_size
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            response = await self._client.post(
                "/api/embed", json={"model": self.model, "input": list(texts)}
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                f"Ollama is unreachable at {self._client.base_url}. Is it running?"
            ) from exc
        if response.status_code == 404:
            raise EmbeddingError(
                f"Model '{self.model}' is not available in Ollama. Run `make models`."
            )
        response.raise_for_status()
        vectors: list[list[float]] = response.json()["embeddings"]
        if len(vectors) != len(texts):
            raise EmbeddingError(f"expected {len(texts)} embeddings, got {len(vectors)}")
        if vectors and len(vectors[0]) != self.dimensions:
            raise EmbeddingError(
                f"'{self.model}' returns {len(vectors[0])}-dimensional vectors but the "
                f"index expects {self.dimensions}. Set EMBEDDING_DIMENSIONS and migrate."
            )
        return vectors

    async def aclose(self) -> None:
        await self._client.aclose()
