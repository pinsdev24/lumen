"""Root GraphQL types: Query, Mutation and Subscription, assembled into one schema.

The schema is exported to schema.graphql (`make schema`); a test fails if the file
drifts from this code, and the frontend generates its TypeScript types from it."""

import uuid
from collections.abc import AsyncGenerator
from importlib.metadata import PackageNotFoundError, version

import strawberry
from strawberry.types import Info

from app.api.graphql.chat import ChatModelInfo, chat_model_info
from app.api.graphql.context import Context
from app.api.graphql.documents import (
    DocumentType,
    PipelineRunType,
    resolve_document,
    resolve_documents,
    resolve_run,
    sessions,
)
from app.api.graphql.graph import CommunityType, EntityType, resolve_community, resolve_entity
from app.api.graphql.questions import (
    AnswerModeEnum,
    ComparisonType,
    QuestionEventType,
    QuestionType,
    resolve_comparison,
    resolve_question,
)
from app.api.graphql.types import (
    ChunkStrategyEnum,
    Health,
    HealthStatus,
    PipelineEventType,
    ServiceHealthType,
    StageEnum,
)
from app.db.models import AnswerMode, ChunkStrategy, Document
from app.generation.events import QuestionEvent, is_terminal, question_channel
from app.pipeline.events import PIPELINE_ORDER
from app.pipeline.publisher import read_stream, subscribe
from app.services.documents import start_run
from app.services.health import run_checks
from app.services.questions import InvalidQuestion, ask, compare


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

    @strawberry.field(description="The model that writes answers, and whether it can think first.")
    async def chat_model(self, info: Info[Context, None]) -> ChatModelInfo:
        return await chat_model_info(info.context.resources.settings)

    @strawberry.field(description="Pipeline stages in the order the worker runs them.")
    def pipeline_stages(self) -> list[StageEnum]:  # type: ignore[valid-type]
        return list(PIPELINE_ORDER)

    documents: list[DocumentType] = strawberry.field(
        resolver=resolve_documents, description="Documents, newest first."
    )
    document: DocumentType | None = strawberry.field(resolver=resolve_document)
    run: PipelineRunType | None = strawberry.field(resolver=resolve_run)
    question: QuestionType | None = strawberry.field(resolver=resolve_question)
    comparison: ComparisonType | None = strawberry.field(resolver=resolve_comparison)
    entity: EntityType | None = strawberry.field(resolver=resolve_entity)
    community: CommunityType | None = strawberry.field(resolver=resolve_community)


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

    @strawberry.mutation(
        description="Ask a question about a processed document. AUTO lets the router pick "
        "the mode. The answer streams through the questionEvents subscription."
    )
    async def ask_question(
        self,
        info: Info[Context, None],
        document_id: strawberry.ID,
        question: str,
        strategy: ChunkStrategyEnum = ChunkStrategy.STRUCTURE,  # type: ignore[valid-type]
        mode: AnswerModeEnum = AnswerMode.AUTO,  # type: ignore[valid-type]
        reasoning: bool = False,
    ) -> QuestionType:
        resources = info.context.resources
        if resources.queue is None:
            raise RuntimeError("The job queue is not available.")
        async with sessions(info) as session:
            try:
                row = await ask(
                    session,
                    resources.queue,
                    resources.settings,
                    uuid.UUID(str(document_id)),
                    question,
                    strategy,
                    mode,
                    reasoning,
                )
            except InvalidQuestion as exc:
                raise ValueError(str(exc)) from exc
            await session.refresh(row)
            return QuestionType.from_model(row)

    @strawberry.mutation(
        description="Ask one question in 2 to 4 modes side by side. Each answer streams "
        "through its own questionEvents subscription."
    )
    async def compare_question(
        self,
        info: Info[Context, None],
        document_id: strawberry.ID,
        question: str,
        modes: list[AnswerModeEnum],  # type: ignore[valid-type]
        strategy: ChunkStrategyEnum = ChunkStrategy.STRUCTURE,  # type: ignore[valid-type]
        reasoning: bool = False,
    ) -> ComparisonType:
        resources = info.context.resources
        if resources.queue is None:
            raise RuntimeError("The job queue is not available.")
        async with sessions(info) as session:
            try:
                rows = await compare(
                    session,
                    resources.queue,
                    resources.settings,
                    uuid.UUID(str(document_id)),
                    question,
                    list(modes),
                    strategy,
                    reasoning,
                )
            except InvalidQuestion as exc:
                raise ValueError(str(exc)) from exc
            for row in rows:
                await session.refresh(row)
            comparison_id = rows[0].comparison_id
            return ComparisonType(
                id=strawberry.ID(str(comparison_id)),
                questions=[QuestionType.from_model(r) for r in rows],
            )


@strawberry.type
class Subscription:
    @strawberry.subscription(description="Live events of one pipeline run, until it ends.")
    async def run_events(
        self, info: Info[Context, None], run_id: strawberry.ID
    ) -> AsyncGenerator[PipelineEventType, None]:
        async for event in subscribe(info.context.resources.redis, uuid.UUID(str(run_id))):
            yield PipelineEventType.from_domain(event)

    @strawberry.subscription(
        description="Live events of one question (status, candidates, answer tokens), "
        "from the first one, until it is answered or fails."
    )
    async def question_events(
        self, info: Info[Context, None], question_id: strawberry.ID
    ) -> AsyncGenerator[QuestionEventType, None]:
        key = question_channel(uuid.UUID(str(question_id)))
        async for event in read_stream(
            info.context.resources.redis, key, QuestionEvent, is_terminal
        ):
            yield QuestionEventType.from_domain(event)


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)
