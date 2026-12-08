"""Ollama implementations of the provider protocols."""

import json
from collections.abc import AsyncIterator, Sequence

import httpx

from app.providers.base import ChatError, ChatMessage, Usage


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


class OllamaChat:
    """Streaming chat with a local Ollama model (POST /api/chat, NDJSON)."""

    provider = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        temperature: float = 0.2,
        timeout: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)

    async def stream(
        self, system: str, messages: Sequence[ChatMessage], *, max_tokens: int
    ) -> AsyncIterator[str | Usage]:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            # Reasoning models (qwen3, deepseek-r1) would otherwise stream their
            # thinking into the answer.
            "think": False,
            "options": {"temperature": self.temperature, "num_predict": max_tokens},
        }
        try:
            async with self._client.stream("POST", "/api/chat", json=body) as response:
                if response.status_code == 404:
                    raise ChatError(
                        f"Model '{self.model}' is not available in Ollama. Run `make models`."
                    )
                if response.status_code >= 400:
                    await response.aread()
                    raise ChatError(f"Ollama returned {response.status_code}: {response.text}")
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if error := chunk.get("error"):
                        raise ChatError(f"Ollama: {error}")
                    if content := chunk.get("message", {}).get("content"):
                        yield content
                    if chunk.get("done"):
                        yield Usage(
                            input_tokens=int(chunk.get("prompt_eval_count", 0)),
                            output_tokens=int(chunk.get("eval_count", 0)),
                        )
                        return
        except httpx.HTTPError as exc:
            raise ChatError(
                f"Ollama is unreachable at {self._client.base_url}. Is it running?"
            ) from exc

    async def aclose(self) -> None:
        await self._client.aclose()
