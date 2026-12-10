"""Runtime configuration, read from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting, read from the environment and `.env` (see `.env.example`).

    Each one has a default that works with `docker compose`, so `make up` needs no
    configuration."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "lumen"
    environment: Literal["local", "test", "production"] = "local"

    # Postgres: source of truth for documents, chunks, vectors, runs and events.
    database_url: str = "postgresql+asyncpg://lumen:lumen@localhost:5432/lumen"

    # Redis: arq job queue and per-run event streams.
    redis_url: str = "redis://localhost:6379/0"

    # Neo4j: the knowledge graph (entities, relations, communities).
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "lumen-dev-password"

    # Model providers. Ollama is the default so the project runs offline at no cost.
    llm_provider: Literal["ollama", "anthropic", "openai"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen3:4b"
    ollama_embed_model: str = "nomic-embed-text"
    # Context window for chat requests. Ollama's own default depends on the machine
    # (4k tokens below 24 GB of GPU memory, e.g. an M1 Air or a CPU container), and a
    # request that overflows it is cut silently: graph and fused prompts plus their answer
    # can pass 4k. 8k fits every prompt Lumen sends; raise it for larger answer_top_k.
    ollama_num_ctx: int = Field(default=8192, ge=2048)
    # How long to wait for one Ollama reply. Ollama often answers one request at a time,
    # so with graph_concurrency requests in flight on a laptop a reply can wait minutes
    # in its queue before it starts: that is not a failure. (At 300 s, 3 of 14 graph
    # chunks timed out on an M1 MacBook Air while questions were being answered.)
    ollama_timeout_seconds: float = Field(default=900.0, ge=10)
    # "fastembed" embeds on the CPU without Ollama (hosted demo, CI eval gate).
    embed_provider: Literal["ollama", "fastembed"] = "ollama"
    fastembed_embed_model: str = "nomic-ai/nomic-embed-text-v1.5-Q"
    # Texts per fastembed (ONNX) call. Memory grows fast with it: on 400-token chunks the
    # worker peaked at 3.5 GB with 32 and 0.7 GB with 4, at the same speed.
    fastembed_batch_size: int = Field(default=4, ge=1)
    embedding_dimensions: int = 768
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_chat_model: str | None = None

    # PDF parsing. "docling" (default) uses layout and table models (OCR off, so PDFs need a
    # text layer); "pdfplumber" is the light parser with no models. Docling downloads its
    # models from Hugging Face on first use (into HF_HOME).
    pdf_parser: Literal["docling", "pdfplumber"] = "docling"

    # Retrieval and answers. An empty RERANKER_MODEL turns reranking off.
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: str = "./data/models"
    retrieval_candidates: int = Field(default=30, ge=1, le=200)
    rerank_top: int = Field(default=20, ge=1, le=100)
    answer_top_k: int = Field(default=6, ge=1, le=20)
    answer_max_tokens: int = Field(default=4096, ge=256)
    max_question_chars: int = Field(default=1000, ge=10)

    # GraphRAG. GRAPH_ENABLED=false skips the graph stages (vector answers still work).
    graph_enabled: bool = True
    graph_concurrency: int = Field(default=4, ge=1, le=32)
    # The longest a worker job may run. Indexing a 15-page report took about 25 min on an
    # M1 MacBook Air with a 4B model; past this the job is cancelled and its run failed.
    job_timeout_minutes: int = Field(default=120, ge=5)
    graph_max_reports: int = Field(default=40, ge=0)
    graph_structured_max_tokens: int = Field(default=2048, ge=256)
    local_search_entities: int = Field(default=10, ge=1, le=100)
    local_search_relations: int = Field(default=30, ge=1, le=300)
    global_max_communities: int = Field(default=8, ge=1, le=100)

    # Tracing: OTLP/HTTP endpoint (e.g. http://jaeger:4318). Unset: tracing is off.
    otel_exporter_otlp_endpoint: str | None = None

    # Router: "model" asks the chat model to classify each AUTO question (one short
    # structured call) and falls back to the rules; "rules" never calls a model.
    router_method: Literal["model", "rules"] = "model"

    # Showcase mode for the hosted demo: replay, rate limits and a hard spend cap.
    demo_mode: bool = False
    demo_daily_budget_usd: float = Field(default=0.03, ge=0)

    # Uploads and chunking.
    storage_dir: str = "./data/uploads"
    max_upload_mb: int = Field(default=50, ge=1)
    fixed_chunk_tokens: int = 300
    fixed_chunk_overlap: int = 50
    structure_chunk_tokens: int = 400
    embed_batch_size: int = 32

    cors_origins: list[str] = ["http://localhost:3000"]
    health_timeout_seconds: float = 2.0


@lru_cache
def get_settings() -> Settings:
    """Read the settings from the environment."""
    return Settings()
