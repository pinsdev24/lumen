"""Documents and pipeline runs: create, enqueue, and track status."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from arq.connections import ArqRedis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    Document,
    DocumentStatus,
    GraphStatus,
    PipelineRun,
    RunStatus,
    StageEvent,
)
from app.pipeline.events import EventKind, Stage


@dataclass(frozen=True, slots=True)
class Ingestion:
    """Result of an upload: the document, the run that was queued, and whether the PDF
    was already known."""

    document_id: uuid.UUID
    run_id: uuid.UUID
    duplicate: bool


def run_config(settings: Settings) -> dict[str, int]:
    """The chunking settings a run records, so a replay shows what produced its chunks."""
    return {
        "fixed_chunk_tokens": settings.fixed_chunk_tokens,
        "fixed_chunk_overlap": settings.fixed_chunk_overlap,
        "structure_chunk_tokens": settings.structure_chunk_tokens,
    }


async def ingest(
    session: AsyncSession, queue: ArqRedis, settings: Settings, filename: str, sha256: str
) -> Ingestion:
    """Register an upload and queue its pipeline run.

    The same file uploaded twice (same SHA-256) maps to the same document; it gets a new
    run only if no run is queued or running for it already.
    """
    document = await session.scalar(select(Document).where(Document.sha256 == sha256))
    duplicate = document is not None
    if document is None:
        document = Document(filename=filename, sha256=sha256)
        session.add(document)
        await session.flush()
    else:
        active = await session.scalar(
            select(PipelineRun)
            .where(
                PipelineRun.document_id == document.id,
                PipelineRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
            )
            .limit(1)
        )
        if active is not None:
            await session.commit()
            return Ingestion(document.id, active.id, duplicate=True)
    run = await start_run(session, queue, settings, document)
    return Ingestion(document.id, run.id, duplicate)


async def start_run(
    session: AsyncSession, queue: ArqRedis, settings: Settings, document: Document
) -> PipelineRun:
    """Create a run for a document, commit it, then hand it to the worker."""
    run = PipelineRun(document_id=document.id, config=run_config(settings))
    session.add(run)
    document.status = DocumentStatus.PROCESSING
    document.graph_status = GraphStatus.PENDING
    await session.commit()
    await queue.enqueue_job("run_pipeline", str(run.id), _job_id=str(run.id))
    return run


async def mark_run_started(session: AsyncSession, run_id: uuid.UUID) -> None:
    """Mark a run as running."""
    await session.execute(
        update(PipelineRun)
        .where(PipelineRun.id == run_id)
        .values(status=RunStatus.RUNNING, started_at=datetime.now(UTC))
    )
    await session.commit()


async def mark_run_finished(
    session: AsyncSession,
    run_id: uuid.UUID,
    document_id: uuid.UUID,
    ok: bool,
    *,
    vector_ready: bool | None = None,
) -> None:
    """Record the outcome. A run that fails in a graph stage still leaves a document
    that answers vector questions: only its graph is marked failed."""
    vector_ready = ok if vector_ready is None else vector_ready
    await session.execute(
        update(PipelineRun)
        .where(PipelineRun.id == run_id)
        .values(
            status=RunStatus.SUCCEEDED if ok else RunStatus.FAILED,
            finished_at=datetime.now(UTC),
        )
    )
    values: dict[str, object] = {
        "status": DocumentStatus.READY if vector_ready else DocumentStatus.FAILED
    }
    if not ok:
        document = await session.get(Document, document_id)
        if document is not None and document.graph_status in (
            GraphStatus.PENDING,
            GraphStatus.BUILDING,
        ):
            values["graph_status"] = GraphStatus.FAILED
    await session.execute(update(Document).where(Document.id == document_id).values(**values))
    await session.commit()


async def fail_stale_runs(session: AsyncSession, older_than: timedelta) -> list[uuid.UUID]:
    """Mark failed the runs still RUNNING that started longer ago than a job may last.

    The worker records every outcome, retrying through a short database outage, but a
    worker killed outright (out of memory, `docker kill`) records nothing, and the run
    would show RUNNING forever. Nothing can still be working on a run older than the job
    timeout, so the worker clears them when it starts.
    """
    cutoff = datetime.now(UTC) - older_than
    stale = list(
        await session.scalars(
            select(PipelineRun).where(
                PipelineRun.status == RunStatus.RUNNING, PipelineRun.started_at < cutoff
            )
        )
    )
    for run in stale:
        indexed = await session.scalar(
            select(StageEvent.id)
            .where(
                StageEvent.run_id == run.id,
                StageEvent.stage == Stage.INDEX.value,
                StageEvent.kind == EventKind.COMPLETED.value,
            )
            .limit(1)
        )
        await mark_run_finished(
            session, run.id, run.document_id, False, vector_ready=indexed is not None
        )
    return [run.id for run in stale]
