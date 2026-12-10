"""Pipeline runner.

Each stage is a handler. The runner emits STARTED and COMPLETED (or FAILED) events
around every handler, so the live view works the same way for every stage. Events go
to the run's Redis Stream for live subscribers and, when the context has a database,
to `stage_events` so finished runs can be replayed.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import StageEvent
from app.db.retry import retry_db
from app.observability import record_failure, set_attributes, tracer
from app.pipeline.events import PIPELINE_ORDER, EventKind, PipelineEvent, Stage
from app.pipeline.parsing import ParserName
from app.pipeline.publisher import publish
from app.providers.base import ChatModel, Embedder


@dataclass
class PipelineDeps:
    """What real stages need. Absent in tests that only exercise the runner."""

    sessions: async_sessionmaker[AsyncSession]
    embedder: Embedder
    document_id: UUID
    pdf_path: Path
    embed_batch_size: int = 32
    filename: str = ""
    pdf_parser: ParserName = "docling"
    # Graph stages run only with a chat model and a Neo4j driver.
    chat: ChatModel | None = None
    graph: AsyncDriver | None = None
    graph_enabled: bool = True
    graph_concurrency: int = 4
    graph_max_reports: int = 40
    structured_max_tokens: int = 2048


@dataclass
class StageContext:
    """What a stage handler receives: the run, its config, earlier stages' results, and
    helpers to report progress."""

    run_id: UUID
    redis: Redis
    config: dict[str, Any] = field(default_factory=dict)
    # Summaries returned by finished stages (what the live view shows), keyed by stage.
    outputs: dict[Stage, Any] = field(default_factory=dict)
    # In-memory results handed from one stage to the next (for example the parsed PDF).
    artifacts: dict[str, Any] = field(default_factory=dict)
    deps: PipelineDeps | None = None
    # The stage that last started, so a run cut short can still report where it stopped.
    current: Stage | None = None

    def require_deps(self) -> PipelineDeps:
        """The pipeline dependencies, or an error for a stage run without them."""
        if self.deps is None:
            raise RuntimeError("this stage needs pipeline dependencies")
        return self.deps

    async def emit(self, event: PipelineEvent) -> None:
        """Publish an event live (Redis Stream) and persist it for replay (Postgres)."""
        await publish(self.redis, event)
        if self.deps is None:
            return
        sessions = self.deps.sessions

        async def persist() -> None:
            async with sessions() as session:
                session.add(
                    StageEvent(
                        run_id=event.run_id,
                        stage=event.stage.value,
                        kind=event.kind.value,
                        message=event.message,
                        progress=event.progress,
                        data=event.data,
                        at=event.at,
                    )
                )
                await session.commit()

        await retry_db(persist, what=f"run {self.run_id}: saving a {event.kind.value} event")

    async def progress(self, stage: Stage, fraction: float, message: str = "", **data: Any) -> None:
        """Emit a PROGRESS event for a stage, `fraction` between 0 and 1."""
        await self.emit(
            PipelineEvent(
                run_id=self.run_id,
                stage=stage,
                kind=EventKind.PROGRESS,
                progress=round(fraction, 4),
                message=message,
                data=data,
            )
        )


StageHandler = Callable[[StageContext], Awaitable[dict[str, Any]]]


def placeholder(stage: Stage) -> StageHandler:
    """A stage that only reports progress, used to exercise the runner."""

    async def handler(ctx: StageContext) -> dict[str, Any]:
        delay = float(ctx.config.get("placeholder_delay_seconds", 0.0))
        for step in range(1, 5):
            await asyncio.sleep(delay / 4)
            await ctx.progress(stage, step / 4)
        return {"placeholder": True}

    return handler


PLACEHOLDER_HANDLERS: dict[Stage, StageHandler] = {s: placeholder(s) for s in PIPELINE_ORDER}


async def execute_pipeline(ctx: StageContext, handlers: dict[Stage, StageHandler]) -> bool:
    """Run every stage in order. Returns True if the run succeeded."""
    for index, stage in enumerate(PIPELINE_ORDER):
        ctx.current = stage
        await ctx.emit(PipelineEvent(run_id=ctx.run_id, stage=stage, kind=EventKind.STARTED))
        try:
            with tracer.start_as_current_span(f"stage.{stage.value}") as span:
                try:
                    result = await handlers[stage](ctx)
                except Exception as exc:
                    record_failure(span, exc)
                    raise
                set_attributes(span, "lumen.output", result)
        except Exception as exc:
            await ctx.emit(
                PipelineEvent(
                    run_id=ctx.run_id,
                    stage=stage,
                    kind=EventKind.FAILED,
                    message=f"{type(exc).__name__}: {exc}",
                )
            )
            return False
        ctx.outputs[stage] = result
        is_last = index == len(PIPELINE_ORDER) - 1
        await ctx.emit(
            PipelineEvent(
                run_id=ctx.run_id,
                stage=stage,
                kind=EventKind.COMPLETED,
                progress=1.0,
                data={**result, "run_finished": is_last},
            )
        )
    return True
