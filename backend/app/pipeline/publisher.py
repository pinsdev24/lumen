"""Publish events to Redis Streams and read them back as async iterators.

Events go to one stream per subject (a pipeline run, a question) rather than plain
pub/sub. A subscriber reads from the start, so a browser that subscribes a moment late
(or reconnects mid-stream) still receives every event, in order, exactly once.
"""

from collections.abc import AsyncIterator, Callable
from uuid import UUID

from pydantic import BaseModel
from redis.asyncio import Redis

from app.pipeline.events import EventKind, PipelineEvent, run_channel

STREAM_TTL_SECONDS = 24 * 60 * 60
STREAM_MAX_LEN = 10_000


async def append(redis: Redis, key: str, event: BaseModel) -> None:
    """Add an event to a stream, capping its length and refreshing its expiry."""
    await redis.xadd(key, {"event": event.model_dump_json()}, maxlen=STREAM_MAX_LEN)
    await redis.expire(key, STREAM_TTL_SECONDS)


async def read_stream[E: BaseModel](
    redis: Redis,
    key: str,
    model: type[E],
    is_terminal: Callable[[E], bool],
    *,
    block_ms: int = 5_000,
) -> AsyncIterator[E]:
    """Yield every event of a stream from its first one, until a terminal event."""
    last_id = "0-0"
    while True:
        response = await redis.xread({key: last_id}, block=block_ms, count=200)
        for _stream, entries in response:
            for entry_id, fields in entries:
                last_id = entry_id
                event = model.model_validate_json(fields["event"])
                yield event
                if is_terminal(event):
                    return


async def publish(redis: Redis, event: PipelineEvent) -> None:
    """Add a pipeline event to its run's stream."""
    await append(redis, run_channel(event.run_id), event)


def is_terminal(event: PipelineEvent) -> bool:
    """A run ends when its last stage completes or any stage fails."""
    return event.kind is EventKind.FAILED or bool(event.data.get("run_finished"))


def subscribe(redis: Redis, run_id: UUID, *, block_ms: int = 5_000) -> AsyncIterator[PipelineEvent]:
    """Every event of a pipeline run from its first one, until the run ends."""
    return read_stream(redis, run_channel(run_id), PipelineEvent, is_terminal, block_ms=block_ms)
