from datetime import datetime
from enum import Enum

import strawberry
from strawberry.scalars import JSON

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
