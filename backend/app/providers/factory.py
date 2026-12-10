"""Build the configured providers from settings."""

from app.config import Settings
from app.providers.base import ChatModel, Embedder, Reranker


def build_embedder(settings: Settings) -> Embedder:
    """Ollama embeddings by default; fastembed (CPU, in-process) when configured, as CI does."""
    if settings.embed_provider == "fastembed":
        from app.providers.fastembed_embedder import FastEmbedEmbedder

        return FastEmbedEmbedder(
            settings.fastembed_embed_model,
            settings.embedding_dimensions,
            cache_dir=settings.model_cache_dir,
            batch_size=settings.fastembed_batch_size,
        )
    from app.providers.ollama import OllamaEmbedder

    return OllamaEmbedder(
        settings.ollama_base_url,
        settings.ollama_embed_model,
        settings.embedding_dimensions,
        batch_size=settings.embed_batch_size,
        timeout=settings.ollama_timeout_seconds,
    )


def build_chat_model(settings: Settings) -> ChatModel:
    """The chat model named by LLM_PROVIDER: ollama (default), anthropic or openai."""
    if settings.llm_provider == "anthropic":
        from app.providers.anthropic import AnthropicChat

        if not settings.anthropic_api_key:
            raise ValueError("LLM_PROVIDER=anthropic needs ANTHROPIC_API_KEY")
        return AnthropicChat(settings.anthropic_api_key, settings.anthropic_model)
    if settings.llm_provider == "openai":
        from app.providers.openai_compatible import OpenAICompatibleChat

        if not settings.openai_chat_model:
            raise ValueError("LLM_PROVIDER=openai needs OPENAI_CHAT_MODEL")
        return OpenAICompatibleChat(
            settings.openai_base_url or "https://api.openai.com/v1",
            settings.openai_chat_model,
            settings.openai_api_key,
        )
    from app.providers.ollama import OllamaChat

    return OllamaChat(
        settings.ollama_base_url,
        settings.ollama_chat_model,
        num_ctx=settings.ollama_num_ctx,
        timeout=settings.ollama_timeout_seconds,
    )


def build_reranker(settings: Settings) -> Reranker | None:
    """The cross-encoder, or None when RERANKER_MODEL is empty."""
    if not settings.reranker_model:
        return None
    from app.retrieval.rerank import FastEmbedReranker

    return FastEmbedReranker(settings.reranker_model, cache_dir=settings.model_cache_dir)
