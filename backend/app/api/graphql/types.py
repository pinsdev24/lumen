"""GraphQL types shared by several resolvers: health, pipeline events and chunks."""

from datetime import datetime
from enum import Enum

import strawberry
from strawberry.scalars import JSON

from app.db.models import Chunk, ChunkStrategy, DocumentStatus, RunStatus, StageEvent
from app.pipeline.events import EventKind, PipelineEvent, Stage
from app.services.health import ServiceHealth

StageEnum = strawberry.enum(Stage, name="Stage")
EventKindEnum = strawberry.enum(EventKind, name="EventKind")


@strawberry.enum
class HealthStatus(Enum):
    OK = "ok"
    DEGRADED = "degraded"


@strawberry.type(name="ServiceHealth")
class ServiceHealthType:
    name: str
    ok: bool
    latency_ms: float
    detail: str

    @classmethod
    def from_domain(cls, health: ServiceHealth) -> "ServiceHealthType":
        return cls(
            name=health.name, ok=health.ok, latency_ms=health.latency_ms, detail=health.detail
        )


@strawberry.type
class Health:
    status: HealthStatus
    version: str
    demo_mode: bool
    services: list[ServiceHealthType]


@strawberry.type(name="PipelineEvent")
class PipelineEventType:
    run_id: strawberry.ID
    stage: StageEnum  # type: ignore[valid-type]
    kind: EventKindEnum  # type: ignore[valid-type]
    message: str
    progress: float | None
    data: JSON
    at: datetime

    @classmethod
    def from_domain(cls, event: PipelineEvent) -> "PipelineEventType":
        return cls(
            run_id=strawberry.ID(str(event.run_id)),
            stage=event.stage,
            kind=event.kind,
            message=event.message,
            progress=event.progress,
            data=JSON(event.data),
            at=event.at,
        )

    @classmethod
    def from_model(cls, event: StageEvent) -> "PipelineEventType":
        return cls(
            run_id=strawberry.ID(str(event.run_id)),
            stage=Stage(event.stage),
            kind=EventKind(event.kind),
            message=event.message,
            progress=event.progress,
            data=JSON(event.data),
            at=event.at,
        )


ChunkStrategyEnum = strawberry.enum(ChunkStrategy, name="ChunkStrategy")
DocumentStatusEnum = strawberry.enum(DocumentStatus, name="DocumentStatus")
RunStatusEnum = strawberry.enum(RunStatus, name="RunStatus")


@strawberry.type(name="Chunk")
class ChunkType:
    id: strawberry.ID
    strategy: ChunkStrategyEnum  # type: ignore[valid-type]
    ordinal: int
    text: str
    heading_path: list[str]
    page_start: int
    page_end: int
    token_count: int
    has_embedding: bool
    bboxes: JSON = strawberry.field(
        description="Regions on the page: [{page, x0, top, x1, bottom}] in PDF points."
    )

    @classmethod
    def from_model(cls, chunk: Chunk) -> "ChunkType":
        return cls(
            id=strawberry.ID(str(chunk.id)),
            strategy=chunk.strategy,
            ordinal=chunk.ordinal,
            text=chunk.text,
            heading_path=list(chunk.heading_path),
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            token_count=chunk.token_count,
            has_embedding=chunk.embedding is not None,
            bboxes=JSON(chunk.bboxes),
        )
