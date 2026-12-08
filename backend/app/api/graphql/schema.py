import uuid
from collections.abc import AsyncGenerator
from importlib.metadata import PackageNotFoundError, version

import strawberry
from strawberry.types import Info

from app.api.graphql.context import Context
from app.api.graphql.documents import (
    DocumentType,
    PipelineRunType,
    resolve_document,
    resolve_documents,
    resolve_run,
    sessions,
)
from app.api.graphql.types import (
    Health,
    HealthStatus,
    PipelineEventType,
    ServiceHealthType,
    StageEnum,
)
from app.db.models import Document
from app.pipeline.events import PIPELINE_ORDER
from app.pipeline.publisher import subscribe
from app.services.documents import start_run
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

    documents: list[DocumentType] = strawberry.field(
        resolver=resolve_documents, description="Documents, newest first."
    )
    document: DocumentType | None = strawberry.field(resolver=resolve_document)
    run: PipelineRunType | None = strawberry.field(resolver=resolve_run)


@strawberry.type
class Mutation:
    @strawberry.mutation(
        description="Run the pipeline again for a document, replacing its chunks. "
        "Upload new documents with POST /api/documents."
    )
    async def reprocess_document(
        self, info: Info[Context, None], id: strawberry.ID
    ) -> PipelineRunType:
        resources = info.context.resources
        if resources.queue is None:
            raise RuntimeError("The job queue is not available.")
        async with sessions(info) as session:
            document = await session.get(Document, uuid.UUID(str(id)))
            if document is None:
                raise ValueError("Document not found.")
            run = await start_run(session, resources.queue, resources.settings, document)
            await session.refresh(run)
            return PipelineRunType.from_model(run)


@strawberry.type
class Subscription:
    @strawberry.subscription(description="Live events of one pipeline run, until it ends.")
    async def run_events(
        self, info: Info[Context, None], run_id: strawberry.ID
    ) -> AsyncGenerator[PipelineEventType, None]:
        async for event in subscribe(info.context.resources.redis, uuid.UUID(str(run_id))):
            yield PipelineEventType.from_domain(event)


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)
