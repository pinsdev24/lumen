"""Any server that speaks the OpenAI chat completions API (OpenAI, vLLM, LM Studio,
llama.cpp, OpenRouter...), streamed over server-sent events with plain httpx."""

import json
from collections.abc import AsyncIterator, Sequence

import httpx

from app.providers.base import ChatError, ChatMessage, Usage


class OpenAICompatibleChat:
    provider = "openai"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        *,
        temperature: float = 0.2,
        timeout: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers=headers,
            timeout=timeout,
            transport=transport,
        )

    async def stream(
        self, system: str, messages: Sequence[ChatMessage], *, max_tokens: int
    ) -> AsyncIterator[str | Usage]:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": self.temperature,
            "max_tokens": max_tokens,
        }
        usage: Usage | None = None
        try:
            async with self._client.stream("POST", "chat/completions", json=body) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise ChatError(
                        f"{self._client.base_url} returned {response.status_code}: {response.text}"
                    )
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line.removeprefix("data:").strip()
                    if payload == "[DONE]":
                        break
                    chunk = json.loads(payload)
                    for choice in chunk.get("choices") or []:
                        if content := (choice.get("delta") or {}).get("content"):
                            yield content
                    if raw := chunk.get("usage"):
                        usage = Usage(
                            input_tokens=int(raw.get("prompt_tokens", 0)),
                            output_tokens=int(raw.get("completion_tokens", 0)),
                        )
        except httpx.HTTPError as exc:
            raise ChatError(f"{self._client.base_url} is unreachable.") from exc
        yield usage or Usage(input_tokens=0, output_tokens=0)

    async def aclose(self) -> None:
        await self._client.aclose()
