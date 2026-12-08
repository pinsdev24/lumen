"""Publish pipeline events and read them back as an async stream.

Events go to a Redis Stream per run rather than plain pub/sub. A subscriber reads the
stream from the beginning, so a browser that subscribes a moment after the run starts
(or reconnects mid-run) still receives every event, in order, exactly once.
"""

from collections.abc import AsyncIterator
from uuid import UUID

from redis.asyncio import Redis

from app.pipeline.events import EventKind, PipelineEvent, run_channel

STREAM_TTL_SECONDS = 24 * 60 * 60
STREAM_MAX_LEN = 10_000


async def publish(redis: Redis, event: PipelineEvent) -> None:
    key = run_channel(event.run_id)
    await redis.xadd(key, {"event": event.model_dump_json()}, maxlen=STREAM_MAX_LEN)
    await redis.expire(key, STREAM_TTL_SECONDS)


def is_terminal(event: PipelineEvent) -> bool:
    """A run ends when its last stage completes or any stage fails."""
    return event.kind is EventKind.FAILED or bool(event.data.get("run_finished"))


async def subscribe(
    redis: Redis, run_id: UUID, *, block_ms: int = 5_000
) -> AsyncIterator[PipelineEvent]:
    """Yield every event of a run from its first one, until the run ends."""
    key = run_channel(run_id)
    last_id = "0-0"
    while True:
        response = await redis.xread({key: last_id}, block=block_ms, count=100)
        for _stream, entries in response:
            for entry_id, fields in entries:
                last_id = entry_id
                event = PipelineEvent.model_validate_json(fields["event"])
                yield event
                if is_terminal(event):
                    return
