import hashlib
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

from app.providers.base import ChatMessage, Usage


class FakeEmbedder:
    """Deterministic vectors derived from a hash of the text."""

    model = "fake-embedder"

    def __init__(self, dimensions: int = 768) -> None:
        self.dimensions = dimensions
        self.calls: list[int] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(len(texts))
        vectors = []
        for text in texts:
            seed = hashlib.sha256(text.encode()).digest()
            vectors.append([seed[i % len(seed)] / 255 for i in range(self.dimensions)])
        return vectors


class FakeQueue:
    """Records jobs instead of sending them to Redis."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue_job(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.jobs.append((name, args))


class FakeReranker:
    """Scores a passage by how many of the query's words it contains."""

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, int]] = []
        self.error = error

    async def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        self.calls.append((query, len(passages)))
        if self.error is not None:
            raise self.error
        words = {w.strip("?.,").lower() for w in query.split()}
        return [float(sum(w.strip(".,").lower() in words for w in p.split())) for p in passages]


class FakeChat:
    """Streams a scripted reply in small pieces, then reports usage."""

    provider = "fake"
    model = "fake-chat"

    def __init__(
        self,
        reply: str = "",
        error: Exception | None = None,
        json_reply: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        self.reply = reply
        self.error = error
        self.json_reply = json_reply
        self.prompts: list[tuple[str, list[ChatMessage]]] = []
        self.json_prompts: list[tuple[str, str]] = []
        self.reasoning_requests: list[bool] = []
        self.can_reason = False

    async def supports_reasoning(self) -> bool:
        return self.can_reason

    async def stream(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int,
        reasoning: bool = False,
    ) -> AsyncIterator[str | Usage]:
        self.prompts.append((system, list(messages)))
        self.reasoning_requests.append(reasoning)
        for i in range(0, len(self.reply), 7):
            yield self.reply[i : i + 7]
        if self.error is not None:
            raise self.error
        yield Usage(input_tokens=123, output_tokens=45)

    async def complete_json(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        schema: dict[str, Any],
        *,
        max_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        user = messages[-1].content
        self.json_prompts.append((system, user))
        if self.json_reply is None:
            raise AssertionError("no JSON reply scripted")
        return self.json_reply(system, user), Usage(input_tokens=10, output_tokens=5)

    async def aclose(self) -> None:
        return None
