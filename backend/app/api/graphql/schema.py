import uuid
from collections.abc import AsyncGenerator
from importlib.metadata import PackageNotFoundError, version

import strawberry
from strawberry.types import Info

from app.api.graphql.context import Context
from app.api.graphql.types import (
    Health,
    HealthStatus,
    PipelineEventType,
    ServiceHealthType,
    StageEnum,
)
from app.pipeline.events import PIPELINE_ORDER
from app.pipeline.publisher import subscribe
from app.services.health import run_checks


def _app_version() -> str:
    try:
        return version("lumen-backend")
    except PackageNotFoundError:
        return "dev"


@strawberry.type
class Query:
    @strawberry.field(description="Status of the API and every dependency it needs.")
    async def health(self, info: Info[Context, None]) -> Health:
        resources = info.context.resources
        results = await run_checks(
            resources.health_checks, resources.settings.health_timeout_seconds
        )
        return Health(
            status=HealthStatus.OK if all(r.ok for r in results) else HealthStatus.DEGRADED,
            version=_app_version(),
            demo_mode=resources.settings.demo_mode,
            services=[ServiceHealthType.from_domain(r) for r in results],
        )

    @strawberry.field(description="Pipeline stages in the order the worker runs them.")
    def pipeline_stages(self) -> list[StageEnum]:  # type: ignore[valid-type]
        return list(PIPELINE_ORDER)


@strawberry.type
class Mutation:
    @strawberry.mutation(
        description=(
            "Start a pipeline run with placeholder stages, to exercise the queue, worker "
            "and event stream end to end. Replaced by document upload in M1."
        )
    )
    async def start_dry_run(self, info: Info[Context, None]) -> strawberry.ID:
        queue = info.context.resources.queue
        if queue is None:
            raise RuntimeError("The job queue is not available.")
        run_id = uuid.uuid4()
        await queue.enqueue_job(
            "run_pipeline", str(run_id), {"placeholder_delay_seconds": 0.6}, _job_id=str(run_id)
        )
        return strawberry.ID(str(run_id))


@strawberry.type
class Subscription:
    @strawberry.subscription(description="Live events of one pipeline run, until it ends.")
    async def run_events(
        self, info: Info[Context, None], run_id: strawberry.ID
    ) -> AsyncGenerator[PipelineEventType, None]:
        async for event in subscribe(info.context.resources.redis, uuid.UUID(str(run_id))):
            yield PipelineEventType.from_domain(event)


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)
