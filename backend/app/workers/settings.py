"""arq worker. Start with: arq app.workers.settings.WorkerSettings"""

import asyncio
import uuid
from pathlib import Path
from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.config import get_settings
from app.db.models import Document, PipelineRun
from app.db.session import make_engine, make_sessionmaker
from app.generation.answer import AnswerDeps
from app.generation.answer import answer_question as run_answer
from app.pipeline.stages import HANDLERS
from app.providers.factory import build_chat_model, build_reranker
from app.providers.ollama import OllamaEmbedder
from app.retrieval.rerank import FastEmbedReranker
from app.services.documents import mark_run_finished, mark_run_started
from app.workers.pipeline import PipelineDeps, StageContext, execute_pipeline


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    ctx["settings"] = settings
    ctx["engine"] = make_engine(settings.database_url)
    ctx["sessions"] = make_sessionmaker(ctx["engine"])
    ctx["embedder"] = OllamaEmbedder(
        settings.ollama_base_url,
        settings.ollama_embed_model,
        settings.embedding_dimensions,
        batch_size=settings.embed_batch_size,
    )
    ctx["chat"] = build_chat_model(settings)
    ctx["reranker"] = build_reranker(settings)
    if isinstance(ctx["reranker"], FastEmbedReranker):
        # Download or load the model in the background while the worker takes jobs.
        ctx["reranker_warm_up"] = asyncio.create_task(ctx["reranker"].warm_up())


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["chat"].aclose()
    await ctx["embedder"].aclose()
    await ctx["engine"].dispose()


async def run_pipeline(ctx: dict[str, Any], run_id: str) -> bool:
    """arq job: run every stage for one pipeline run and record the outcome."""
    sessions = ctx["sessions"]
    rid = uuid.UUID(run_id)
    async with sessions() as session:
        run = await session.get(PipelineRun, rid)
        if run is None:
            raise LookupError(f"pipeline run {run_id} not found")
        document = await session.get(Document, run.document_id)
        assert document is not None
        config, document_id, sha = dict(run.config), document.id, document.sha256
        await mark_run_started(session, rid)

    settings = ctx["settings"]
    stage_ctx = StageContext(
        run_id=rid,
        redis=ctx["redis"],
        config=config,
        deps=PipelineDeps(
            sessions=sessions,
            embedder=ctx["embedder"],
            document_id=document_id,
            pdf_path=Path(settings.storage_dir) / f"{sha}.pdf",
            embed_batch_size=settings.embed_batch_size,
        ),
    )
    ok = await execute_pipeline(stage_ctx, HANDLERS)
    async with sessions() as session:
        await mark_run_finished(session, rid, document_id, ok)
    return ok


async def answer_question(ctx: dict[str, Any], question_id: str) -> bool:
    """arq job: answer one question and stream its progress."""
    settings = ctx["settings"]
    deps = AnswerDeps(
        sessions=ctx["sessions"],
        redis=ctx["redis"],
        embedder=ctx["embedder"],
        reranker=ctx["reranker"],
        chat=ctx["chat"],
        reranker_name=settings.reranker_model or None,
        candidates_per_retriever=settings.retrieval_candidates,
        rerank_top=settings.rerank_top,
        top_k=settings.answer_top_k,
        max_tokens=settings.answer_max_tokens,
    )
    return await run_answer(deps, uuid.UUID(question_id))


class WorkerSettings:
    functions: ClassVar[list[Any]] = [run_pipeline, answer_question]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30
