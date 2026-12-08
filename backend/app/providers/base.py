"""Provider protocols. Every model dependency sits behind one of these interfaces, so
Ollama, Claude or any OpenAI-compatible API is a configuration change."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str  # "user" | "assistant"; the system prompt is passed separately
    content: str


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int


class ChatError(RuntimeError):
    """A chat provider failed in a way the user should read (unreachable, refused...)."""


@runtime_checkable
class Embedder(Protocol):
    dimensions: int

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


@runtime_checkable
class Reranker(Protocol):
    async def rerank(self, query: str, passages: Sequence[str]) -> list[float]: ...


@runtime_checkable
class ChatModel(Protocol):
    provider: str
    model: str

    def stream(
        self, system: str, messages: Sequence[ChatMessage], *, max_tokens: int
    ) -> AsyncIterator[str | Usage]:
        """Yield the answer as text deltas, then one Usage once the reply is complete."""
        ...

    async def aclose(self) -> None: ...
