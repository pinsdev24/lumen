"""Chat providers against recorded wire formats (no network)."""

import json
from collections.abc import Callable

import anthropic
import httpx
import httpx2  # the HTTP client the Anthropic SDK is built on
import pytest

from app.providers.anthropic import FALLBACK_BETA, AnthropicChat
from app.providers.base import ChatError, ChatMessage, ChatModel, Usage
from app.providers.ollama import OllamaChat
from app.providers.openai_compatible import OpenAICompatibleChat

MESSAGES = [ChatMessage(role="user", content="Question?")]

Handler = Callable[[httpx.Request], httpx.Response]


async def collect(chat: ChatModel) -> tuple[str, Usage | None]:
    text, usage = "", None
    async for piece in chat.stream("Be brief.", MESSAGES, max_tokens=100):
        if isinstance(piece, Usage):
            usage = piece
        else:
            text += piece
    return text, usage


async def test_ollama_streams_ndjson_and_reports_usage() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        lines = [
            {"message": {"role": "assistant", "content": "Hello "}, "done": False},
            {"message": {"role": "assistant", "content": "[1]."}, "done": False},
            {"message": {"content": ""}, "done": True, "prompt_eval_count": 50, "eval_count": 4},
        ]
        return httpx.Response(200, text="\n".join(json.dumps(line) for line in lines))

    chat = OllamaChat("http://ollama", "qwen3:4b", transport=httpx.MockTransport(handler))
    text, usage = await collect(chat)

    assert text == "Hello [1]."
    assert usage == Usage(50, 4)
    assert seen["think"] is False
    assert seen["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Question?"},
    ]


async def test_ollama_sends_the_context_window_and_warns_before_overflow(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sent: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        done = {"message": {"content": "{}"}, "done": True, "prompt_eval_count": 1}
        return httpx.Response(200, text=json.dumps(done))

    chat = OllamaChat(
        "http://ollama", "qwen3:4b", num_ctx=2048, transport=httpx.MockTransport(handler)
    )
    await collect(chat)
    assert sent[-1]["options"] == {"temperature": 0.2, "num_predict": 100, "num_ctx": 2048}
    assert "OLLAMA_NUM_CTX" not in caplog.text

    long_prompt = [ChatMessage(role="user", content="word " * 1000)]  # ~1,700 tokens
    await chat.complete_json("Reply in JSON.", long_prompt, {"type": "object"}, max_tokens=512)
    assert sent[-1]["options"] == {"temperature": 0, "num_predict": 512, "num_ctx": 2048}
    assert "may not fit OLLAMA_NUM_CTX=2048" in caplog.text


async def test_ollama_missing_model_says_how_to_fix_it() -> None:
    chat = OllamaChat(
        "http://ollama", "nope", transport=httpx.MockTransport(lambda r: httpx.Response(404))
    )
    with pytest.raises(ChatError, match="make models"):
        await collect(chat)


async def test_openai_compatible_streams_sse() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-test"
        events = [
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"content": "Hi"}}]},
            {"choices": [{"delta": {"content": " there"}}]},
            {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2}},
        ]
        body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    chat = OpenAICompatibleChat(
        "http://llm/v1", "gpt-test", "sk-test", transport=httpx.MockTransport(handler)
    )
    assert await collect(chat) == ("Hi there", Usage(9, 2))


def anthropic_stream(text_parts: list[str], stop_reason: str) -> str:
    events: list[tuple[str, dict[str, object]]] = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-opus-5-5",
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 30, "output_tokens": 1},
                },
            },
        ),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
    ]
    for part in text_parts:
        events.append(
            (
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": part},
                },
            )
        )
    events += [
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                "usage": {"output_tokens": 7},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)


def anthropic_chat(handler: Callable[[httpx2.Request], httpx2.Response]) -> AnthropicChat:
    client = anthropic.AsyncAnthropic(
        api_key="sk-ant-test",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        max_retries=0,
    )
    return AnthropicChat("sk-ant-test", "claude-opus-5-5", client=client)


async def test_anthropic_streams_text_with_refusal_fallbacks_on() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(
            200,
            text=anthropic_stream(["The answer ", "is 42 [1]."], "end_turn"),
            headers={"content-type": "text/event-stream"},
        )

    text, usage = await collect(anthropic_chat(handler))

    assert text == "The answer is 42 [1]."
    assert usage == Usage(30, 7)
    body = json.loads(requests[0].content)
    assert body["model"] == "claude-opus-5-5"
    assert body["system"] == "Be brief."
    assert body["fallbacks"] == "default"
    assert FALLBACK_BETA in requests[0].headers["anthropic-beta"]


async def test_anthropic_refusal_becomes_a_readable_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, text=anthropic_stream([], "refusal"), headers={"content-type": "text/event-stream"}
        )

    with pytest.raises(ChatError, match="declined"):
        await collect(anthropic_chat(handler))


async def test_anthropic_bad_key_is_explained() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            401,
            json={"type": "error", "error": {"type": "authentication_error", "message": "bad"}},
        )

    with pytest.raises(ChatError, match="ANTHROPIC_API_KEY"):
        await collect(anthropic_chat(handler))
