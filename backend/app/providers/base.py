"""Provider protocols. Every model dependency sits behind one of these interfaces, so
Ollama, Claude or any OpenAI-compatible API is a configuration change."""

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One turn of a conversation."""

    role: str  # "user" | "assistant"; the system prompt is passed separately
    content: str


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens a model call consumed."""

    input_tokens: int
    output_tokens: int


class ChatError(RuntimeError):
    """A chat provider failed in a way the user should read (unreachable, refused...)."""


def parse_json_reply(text: str) -> dict[str, Any]:
    """Parse a structured reply. Providers constrain output to the schema, but a local
    model can still wrap it in a code fence or stop early; both become a ChatError."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").removeprefix("json").strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ChatError(f"The model returned invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ChatError("The model returned JSON that is not an object.")
    return value


class EmbeddingError(RuntimeError):
    """An embedding provider is unreachable, misconfigured or returned bad vectors."""


@runtime_checkable
class Embedder(Protocol):
    """Turns texts into vectors of `dimensions` floats."""

    dimensions: int

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


@runtime_checkable
class Reranker(Protocol):
    """Scores passages against a query; higher is more relevant."""

    async def rerank(self, query: str, passages: Sequence[str]) -> list[float]: ...


@runtime_checkable
class ChatModel(Protocol):
    """A chat model that streams answers and returns schema-constrained JSON."""

    provider: str
    model: str

    def stream(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int,
        reasoning: bool = False,
    ) -> AsyncIterator[str | Usage]:
        """Yield the answer as text deltas, then one Usage once the reply is complete.
        With reasoning, a model that can think first streams its thinking wrapped in
        <think>...</think>; models that cannot ignore the flag."""
        ...

    async def supports_reasoning(self) -> bool:
        """Whether this model can think before answering when asked to."""
        ...

    async def complete_json(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        schema: dict[str, Any],
        *,
        max_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        """A reply constrained to a JSON Schema (graph extraction, community reports)."""
        ...

    async def aclose(self) -> None: ...
