"""The ingestion pipeline as an arq job.

Each stage is a handler registered in STAGE_HANDLERS. The runner emits STARTED and
COMPLETED (or FAILED) events around every handler, so the live view works the same way
for every stage. In M0 every handler is a placeholder; M1 replaces parse, chunk, embed
and index with real implementations, and M3 the graph stages.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from app.pipeline.events import PIPELINE_ORDER, EventKind, PipelineEvent, Stage
from app.pipeline.publisher import publish


@dataclass
class StageContext:
    run_id: UUID
    redis: Redis
    config: dict[str, Any] = field(default_factory=dict)
    # Outputs of earlier stages, keyed by stage. Later stages read what they need.
    outputs: dict[Stage, Any] = field(default_factory=dict)

    async def progress(self, stage: Stage, fraction: float, message: str = "") -> None:
        await publish(
            self.redis,
            PipelineEvent(
                run_id=self.run_id,
                stage=stage,
                kind=EventKind.PROGRESS,
                progress=fraction,
                message=message,
            ),
        )


StageHandler = Callable[[StageContext], Awaitable[dict[str, Any]]]


def _placeholder(stage: Stage) -> StageHandler:
    async def handler(ctx: StageContext) -> dict[str, Any]:
        delay = float(ctx.config.get("placeholder_delay_seconds", 0.0))
        for step in range(1, 5):
            await asyncio.sleep(delay / 4)
            await ctx.progress(stage, step / 4)
        return {"placeholder": True}

    return handler


STAGE_HANDLERS: dict[Stage, StageHandler] = {stage: _placeholder(stage) for stage in PIPELINE_ORDER}


async def execute_pipeline(
    ctx: StageContext, handlers: dict[Stage, StageHandler] | None = None
) -> bool:
    """Run every stage in order. Returns True if the run succeeded."""
    handlers = handlers or STAGE_HANDLERS
    for index, stage in enumerate(PIPELINE_ORDER):
        await publish(
            ctx.redis, PipelineEvent(run_id=ctx.run_id, stage=stage, kind=EventKind.STARTED)
        )
        try:
            result = await handlers[stage](ctx)
        except Exception as exc:
            await publish(
                ctx.redis,
                PipelineEvent(
                    run_id=ctx.run_id,
                    stage=stage,
                    kind=EventKind.FAILED,
                    message=f"{type(exc).__name__}: {exc}",
                ),
            )
            return False
        ctx.outputs[stage] = result
        is_last = index == len(PIPELINE_ORDER) - 1
        await publish(
            ctx.redis,
            PipelineEvent(
                run_id=ctx.run_id,
                stage=stage,
                kind=EventKind.COMPLETED,
                progress=1.0,
                data={**result, "run_finished": is_last},
            ),
        )
    return True


async def run_pipeline(arq_ctx: dict[str, Any], run_id: str, config: dict[str, Any]) -> bool:
    """arq entry point. arq passes its own Redis connection in the job context."""
    ctx = StageContext(run_id=UUID(run_id), redis=arq_ctx["redis"], config=config)
    return await execute_pipeline(ctx)
