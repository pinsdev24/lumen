"""Typed pipeline events.

Every pipeline stage publishes events to a per-run Redis stream. The API relays them
to the browser through the `runEvents` GraphQL subscription, and the worker also
persists them so a finished run can be replayed (this is what the demo uses).
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class Stage(StrEnum):
    """The pipeline stages, named as the browser shows them."""

    PARSE = "parse"
    CHUNK = "chunk"
    EMBED = "embed"
    INDEX = "index"
    EXTRACT_GRAPH = "extract_graph"
    RESOLVE_ENTITIES = "resolve_entities"
    COMMUNITIES = "communities"
    SUMMARIZE = "summarize"


# The order the worker runs stages in. Vector stages come first so questions can be
# answered with vector RAG while the (slower) graph is still being built.
PIPELINE_ORDER: tuple[Stage, ...] = (
    Stage.PARSE,
    Stage.CHUNK,
    Stage.EMBED,
    Stage.INDEX,
    Stage.EXTRACT_GRAPH,
    Stage.RESOLVE_ENTITIES,
    Stage.COMMUNITIES,
    Stage.SUMMARIZE,
)


class EventKind(StrEnum):
    """What happened to a stage."""

    STARTED = "started"
    PROGRESS = "progress"
    COMPLETED = "completed"
    FAILED = "failed"


class PipelineEvent(BaseModel):
    """One event of a run. `data` carries the stage's summary (counts, sizes, merges...)."""

    run_id: UUID
    stage: Stage
    kind: EventKind
    message: str = ""
    progress: float | None = Field(default=None, ge=0.0, le=1.0)
    data: dict[str, Any] = Field(default_factory=dict)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def run_channel(run_id: UUID) -> str:
    """Redis stream key holding the events of one pipeline run."""
    return f"lumen:run:{run_id}:events"
