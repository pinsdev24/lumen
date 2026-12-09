"""Claude through the official Anthropic SDK.

Refusal fallbacks are on: if the model declines in a category that has a recommended
substitute, the API serves the request with that model inside the same call. A refusal
that still stands ends the answer with a ChatError instead of an empty reply.
"""

from collections.abc import AsyncIterator, Sequence
from typing import Any, cast

import anthropic
from anthropic.types.beta import BetaMessageParam

from app.providers.base import ChatError, ChatMessage, Usage, parse_json_reply

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicChat:
    """Claude through the Anthropic API."""

    provider = "anthropic"

    def __init__(self, api_key: str, model: str, *, client: anthropic.AsyncAnthropic | None = None):
        self.model = model
        self._client = client or anthropic.AsyncAnthropic(api_key=api_key)

    async def supports_reasoning(self) -> bool:
        # Not wired for this provider yet: Lumen asks it for plain answers.
        return False

    async def stream(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int,
        reasoning: bool = False,
    ) -> AsyncIterator[str | Usage]:
        try:
            async with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[
                    cast(BetaMessageParam, {"role": m.role, "content": m.content}) for m in messages
                ],
                betas=[FALLBACK_BETA],
                fallbacks="default",
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ChatError("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY.") from exc
        except anthropic.APIConnectionError as exc:
            raise ChatError("The Anthropic API is unreachable.") from exc
        except anthropic.APIStatusError as exc:
            raise ChatError(f"The Anthropic API returned {exc.status_code}: {exc.message}") from exc
        if final.stop_reason == "refusal":
            raise ChatError("Claude declined to answer this question.")
        yield Usage(
            input_tokens=final.usage.input_tokens,
            output_tokens=final.usage.output_tokens,
        )

    async def complete_json(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        schema: dict[str, Any],
        *,
        max_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        try:
            async with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[
                    cast(BetaMessageParam, {"role": m.role, "content": m.content}) for m in messages
                ],
                output_config={"format": {"type": "json_schema", "schema": schema}},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            ) as stream:
                final = await stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ChatError("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY.") from exc
        except anthropic.APIConnectionError as exc:
            raise ChatError("The Anthropic API is unreachable.") from exc
        except anthropic.APIStatusError as exc:
            raise ChatError(f"The Anthropic API returned {exc.status_code}: {exc.message}") from exc
        if final.stop_reason == "refusal":
            raise ChatError("Claude declined this request.")
        if final.stop_reason == "max_tokens":
            raise ChatError("The structured reply was cut off; raise the token limit.")
        text = next((b.text for b in final.content if b.type == "text"), "")
        usage = Usage(final.usage.input_tokens, final.usage.output_tokens)
        return parse_json_reply(text), usage

    async def aclose(self) -> None:
        await self._client.close()
