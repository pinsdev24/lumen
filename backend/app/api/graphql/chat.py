"""The answering model as the UI needs to know it."""

import strawberry

from app.config import Settings
from app.providers.ollama import ollama_supports_thinking


@strawberry.type(name="ChatModel")
class ChatModelInfo:
    provider: str
    model: str
    reasoning: bool = strawberry.field(
        description="Whether the model can think before answering, so the reader can "
        "turn reasoning on per question."
    )


async def chat_model_info(settings: Settings) -> ChatModelInfo:
    """Read from settings, without building a client: only Ollama reports thinking
    support today; other providers answer without it."""
    if settings.llm_provider == "anthropic":
        return ChatModelInfo(provider="anthropic", model=settings.anthropic_model, reasoning=False)
    if settings.llm_provider == "openai":
        return ChatModelInfo(
            provider="openai", model=settings.openai_chat_model or "", reasoning=False
        )
    return ChatModelInfo(
        provider="ollama",
        model=settings.ollama_chat_model,
        reasoning=await ollama_supports_thinking(
            settings.ollama_base_url, settings.ollama_chat_model
        ),
    )
