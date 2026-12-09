import json

import httpx
import pytest

from app.providers.base import ChatError, ChatMessage
from app.providers.ollama import (
    EmbeddingError,
    OllamaChat,
    OllamaEmbedder,
    ollama_supports_thinking,
)


def embedder(handler: httpx.MockTransport, dimensions: int = 3) -> OllamaEmbedder:
    return OllamaEmbedder("http://ollama", "nomic-embed-text", dimensions, transport=handler)


async def test_embeds_a_batch_in_one_request() -> None:
    seen: list[dict[str, object]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]] * len(body["input"])})

    vectors = await embedder(httpx.MockTransport(handle)).embed(["a", "b"])

    assert vectors == [[0.1, 0.2, 0.3], [0.1, 0.2, 0.3]]
    assert seen == [{"model": "nomic-embed-text", "input": ["a", "b"]}]


async def test_explains_a_missing_model() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(404, json={"error": "not found"}))
    with pytest.raises(EmbeddingError, match="make models"):
        await embedder(transport).embed(["a"])


async def test_rejects_vectors_of_the_wrong_size() -> None:
    transport = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})
    )
    with pytest.raises(EmbeddingError, match="2-dimensional"):
        await embedder(transport).embed(["a"])


async def test_explains_an_unreachable_server() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(EmbeddingError, match="unreachable"):
        await embedder(httpx.MockTransport(refuse)).embed(["a"])


def test_the_timeout_setting_reaches_both_ollama_clients() -> None:
    from app.config import Settings
    from app.providers.factory import build_chat_model, build_embedder

    settings = Settings(ollama_timeout_seconds=42)
    for provider in (build_chat_model(settings), build_embedder(settings)):
        assert provider._client.timeout.read == 42  # type: ignore[union-attr]


async def test_says_a_busy_server_timed_out_rather_than_unreachable() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    chat = OllamaChat("http://ollama", "qwen3:4b", transport=httpx.MockTransport(slow))
    with pytest.raises(ChatError, match="did not answer within 300 s"):
        await chat.complete_json("s", [ChatMessage("user", "hi")], {}, max_tokens=10)


def ndjson(*chunks: dict[str, object]) -> httpx.Response:
    return httpx.Response(200, text="\n".join(json.dumps(c) for c in chunks))


async def test_streams_thinking_inside_think_tags_when_asked() -> None:
    sent: list[dict[str, object]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return ndjson(
            {"message": {"thinking": "Passage [1] "}},
            {"message": {"thinking": "has it."}},
            {"message": {"content": "3 percent [1]."}},
            {"done": True, "prompt_eval_count": 10, "eval_count": 5},
        )

    chat = OllamaChat("http://ollama", "qwen3:8b", transport=httpx.MockTransport(handle))
    pieces = [
        p async for p in chat.stream("s", [ChatMessage("user", "q")], max_tokens=50, reasoning=True)
    ]

    text = "".join(p for p in pieces if isinstance(p, str))
    assert text == "<think>Passage [1] has it.</think>\n\n3 percent [1]."
    assert sent[0]["think"] is True


async def test_does_not_ask_for_thinking_by_default() -> None:
    sent: list[dict[str, object]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return ndjson({"message": {"content": "ok"}}, {"done": True})

    chat = OllamaChat("http://ollama", "qwen3:8b", transport=httpx.MockTransport(handle))
    _ = [p async for p in chat.stream("s", [ChatMessage("user", "q")], max_tokens=50)]
    assert sent[0]["think"] is False


async def test_reads_thinking_support_from_model_capabilities() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        caps = ["completion", "thinking"] if model == "qwen3:8b" else ["completion"]
        return httpx.Response(200, json={"capabilities": caps})

    transport = httpx.MockTransport(handle)
    assert await ollama_supports_thinking("http://caps", "qwen3:8b", transport=transport)
    assert not await ollama_supports_thinking("http://caps", "llama3.2", transport=transport)


async def test_an_unknown_model_cannot_think() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(404, json={"error": "not found"}))
    assert not await ollama_supports_thinking("http://missing", "nope", transport=transport)
