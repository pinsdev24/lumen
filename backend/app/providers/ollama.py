"""Ollama implementations of the provider protocols."""

import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.providers.base import ChatError, ChatMessage, EmbeddingError, Usage, parse_json_reply

__all__ = ["EmbeddingError", "OllamaChat", "OllamaEmbedder"]

logger = logging.getLogger(__name__)
# Tokens kept free for a reply when checking that a prompt fits the window. Answers are
# usually a few hundred tokens.
REPLY_RESERVE = 1024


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
        seed: int | None = None,
        num_ctx: int | None = None,
        timeout: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        # A fixed seed makes sampling repeatable (evals pin it with temperature 0).
        self.seed = seed
        # Sent with every request so Ollama never falls back to a smaller default window.
        self.num_ctx = num_ctx
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)

    def _options(self, temperature: float, max_tokens: int) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": temperature, "num_predict": max_tokens}
        if self.seed is not None:
            options["seed"] = self.seed
        if self.num_ctx is not None:
            options["num_ctx"] = self.num_ctx
        return options

    def _check_window(self, system: str, messages: Sequence[ChatMessage], reserve: int) -> None:
        """Warn when a prompt plus room for its reply may not fit the context window.
        Ollama would then cut the prompt (losing the system prompt and early passages)
        or shift the window during generation, without any error."""
        if self.num_ctx is None:
            return
        chars = len(system) + sum(len(m.content) for m in messages)
        estimate = chars // 3  # a cautious tokens-per-character estimate for English
        if estimate + reserve > self.num_ctx:
            logger.warning(
                "Prompt of about %d tokens plus %d for the reply may not fit OLLAMA_NUM_CTX=%d; "
                "Ollama would truncate it silently. Raise OLLAMA_NUM_CTX.",
                estimate,
                reserve,
                self.num_ctx,
            )

    async def stream(
        self, system: str, messages: Sequence[ChatMessage], *, max_tokens: int
    ) -> AsyncIterator[str | Usage]:
        self._check_window(system, messages, REPLY_RESERVE)
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            # Reasoning models (qwen3, deepseek-r1) would otherwise stream their
            # thinking into the answer.
            "think": False,
            "options": self._options(self.temperature, max_tokens),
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

    def _messages(self, system: str, messages: Sequence[ChatMessage]) -> list[dict[str, str]]:
        return [{"role": "system", "content": system}] + [
            {"role": m.role, "content": m.content} for m in messages
        ]

    async def complete_json(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        schema: dict[str, Any],
        *,
        max_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        self._check_window(system, messages, min(max_tokens, REPLY_RESERVE))
        body = {
            "model": self.model,
            "messages": self._messages(system, messages),
            "stream": False,
            "think": False,
            "format": schema,  # Ollama constrains decoding to the schema
            "options": self._options(0, max_tokens),
        }
        try:
            response = await self._client.post("/api/chat", json=body)
        except httpx.HTTPError as exc:
            raise ChatError(
                f"Ollama is unreachable at {self._client.base_url}. Is it running?"
            ) from exc
        if response.status_code == 404:
            raise ChatError(f"Model '{self.model}' is not available in Ollama. Run `make models`.")
        if response.status_code >= 400:
            raise ChatError(f"Ollama returned {response.status_code}: {response.text}")
        payload = response.json()
        usage = Usage(
            input_tokens=int(payload.get("prompt_eval_count", 0)),
            output_tokens=int(payload.get("eval_count", 0)),
        )
        return parse_json_reply(payload.get("message", {}).get("content", "")), usage

    async def aclose(self) -> None:
        await self._client.aclose()
