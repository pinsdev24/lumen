import json

import httpx
import pytest

from app.providers.ollama import EmbeddingError, OllamaEmbedder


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
