from typing import Any
from uuid import uuid4

from redis.asyncio import Redis

from app.pipeline.events import PIPELINE_ORDER, EventKind, PipelineEvent, Stage
from app.pipeline.publisher import subscribe
from app.workers.pipeline import PLACEHOLDER_HANDLERS, StageContext, execute_pipeline


async def _read_all(redis: Redis, run_id: Any) -> list[PipelineEvent]:
    return [event async for event in subscribe(redis, run_id, block_ms=100)]


async def test_every_stage_starts_and_completes_in_order(redis: Redis) -> None:
    run_id = uuid4()

    ok = await execute_pipeline(StageContext(run_id=run_id, redis=redis), PLACEHOLDER_HANDLERS)
    # Subscribing after the run finished still yields every event: late joiners and
    # reconnecting browsers see the whole run.
    events = await _read_all(redis, run_id)

    assert ok
    lifecycle = [(e.stage, e.kind) for e in events if e.kind is not EventKind.PROGRESS]
    expected = [(s, k) for s in PIPELINE_ORDER for k in (EventKind.STARTED, EventKind.COMPLETED)]
    assert lifecycle == expected
    assert events[-1].data["run_finished"] is True


async def test_a_failing_stage_ends_the_run(redis: Redis) -> None:
    async def boom(ctx: StageContext) -> dict[str, Any]:
        raise ValueError("unreadable PDF")

    run_id = uuid4()
    handlers = {**PLACEHOLDER_HANDLERS, Stage.CHUNK: boom}

    ok = await execute_pipeline(StageContext(run_id=run_id, redis=redis), handlers)
    events = await _read_all(redis, run_id)

    assert not ok
    assert events[-1].stage is Stage.CHUNK
    assert events[-1].kind is EventKind.FAILED
    assert "unreadable PDF" in events[-1].message
    assert all(e.stage in (Stage.PARSE, Stage.CHUNK) for e in events)
