"""arq worker. Start with: arq app.workers.settings.WorkerSettings"""

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.config import get_settings
from app.db.models import Document, PipelineRun
from app.db.session import make_engine, make_sessionmaker
from app.generation.answer import AnswerDeps
from app.generation.answer import answer_question as run_answer
from app.graph.store import ensure_schema, make_driver
from app.observability import setup_tracing, shutdown_tracing, tracer
from app.pipeline.events import Stage
from app.pipeline.stages import HANDLERS
from app.providers.factory import build_chat_model, build_embedder, build_reranker
from app.retrieval.rerank import FastEmbedReranker
from app.services.documents import mark_run_finished, mark_run_started
from app.workers.pipeline import PipelineDeps, StageContext, execute_pipeline

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    """Open the worker's connections and providers once, shared by every job."""
    settings = get_settings()
    ctx["settings"] = settings
    setup_tracing("lumen-worker", settings.otel_exporter_otlp_endpoint)
    ctx["engine"] = make_engine(settings.database_url)
    ctx["sessions"] = make_sessionmaker(ctx["engine"])
    ctx["embedder"] = build_embedder(settings)
    ctx["chat"] = build_chat_model(settings)
    ctx["graph"] = make_driver(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        await ensure_schema(ctx["graph"], settings.embedding_dimensions)
    except Exception as exc:  # Neo4j may still be starting; graph stages will report it
        logger.warning("Neo4j schema setup skipped: %s", exc)
    ctx["reranker"] = build_reranker(settings)
    if isinstance(ctx["reranker"], FastEmbedReranker):
        # Download or load the model in the background while the worker takes jobs.
        ctx["reranker_warm_up"] = asyncio.create_task(ctx["reranker"].warm_up())


async def shutdown(ctx: dict[str, Any]) -> None:
    """Flush traces and close the worker's connections."""
    shutdown_tracing()
    await ctx["graph"].close()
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
        filename = document.filename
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
            filename=filename,
            chat=ctx.get("chat"),
            graph=ctx.get("graph"),
            graph_enabled=settings.graph_enabled,
            graph_concurrency=settings.graph_concurrency,
            graph_max_reports=settings.graph_max_reports,
            structured_max_tokens=settings.graph_structured_max_tokens,
        ),
    )
    with tracer.start_as_current_span(
        "pipeline_run",
        attributes={"lumen.run.id": run_id, "lumen.document.id": str(document_id)},
    ) as span:
        ok = await execute_pipeline(stage_ctx, HANDLERS)
        span.set_attribute("lumen.succeeded", ok)
    async with sessions() as session:
        await mark_run_finished(
            session, rid, document_id, ok, vector_ready=Stage.INDEX in stage_ctx.outputs
        )
    return ok


def answer_deps(ctx: dict[str, Any]) -> AnswerDeps:
    """The answer job's dependencies, from the worker context (also used by evals)."""
    settings = ctx["settings"]
    return AnswerDeps(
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
        graph=ctx.get("graph"),
        local_entities=settings.local_search_entities,
        local_relations=settings.local_search_relations,
        global_communities=settings.global_max_communities,
        concurrency=settings.graph_concurrency,
        router_method=settings.router_method,
    )


async def answer_question(ctx: dict[str, Any], question_id: str) -> bool:
    """arq job: answer one question."""
    return await run_answer(answer_deps(ctx), uuid.UUID(question_id))


class WorkerSettings:
    """arq configuration: the two jobs, and up to four running at once."""

    functions: ClassVar[list[Any]] = [run_pipeline, answer_question]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30
