"""arq worker. Start with: arq app.workers.settings.WorkerSettings"""

import uuid
from pathlib import Path
from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.config import get_settings
from app.db.models import Document, PipelineRun
from app.db.session import make_engine, make_sessionmaker
from app.pipeline.stages import HANDLERS
from app.providers.ollama import OllamaEmbedder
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


async def shutdown(ctx: dict[str, Any]) -> None:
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


class WorkerSettings:
    functions: ClassVar[list[Any]] = [run_pipeline]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30
