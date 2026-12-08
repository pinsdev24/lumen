"""Provider protocols. Every model dependency sits behind one of these interfaces, so
Ollama, Claude or any OpenAI-compatible API is a configuration change. Implementations
arrive with the milestones that need them (embeddings in M1, generation in M2)."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int


@runtime_checkable
class Embedder(Protocol):
    dimensions: int

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


@runtime_checkable
class Reranker(Protocol):
    async def rerank(self, query: str, passages: Sequence[str]) -> list[float]: ...


@runtime_checkable
class ChatModel(Protocol):
    name: str

    def stream(self, messages: Sequence[ChatMessage]) -> AsyncIterator[str]: ...

    async def complete_json(
        self, messages: Sequence[ChatMessage], schema: dict[str, object]
    ) -> tuple[dict[str, object], Usage]:
        """Structured output, used for entity and relation extraction."""
        ...
