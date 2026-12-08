"""GraphQL types and resolvers for documents and pipeline runs."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Annotated

import strawberry
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from strawberry.scalars import JSON
from strawberry.types import Info

from app.api.graphql.context import Context
from app.api.graphql.types import (
    ChunkStrategyEnum,
    ChunkType,
    DocumentStatusEnum,
    PipelineEventType,
    RunStatusEnum,
)
from app.db.models import Chunk, ChunkStrategy, Document, PipelineRun, StageEvent

if TYPE_CHECKING:
    from app.api.graphql.graph import GraphStatusEnum, KnowledgeGraph
    from app.api.graphql.questions import QuestionType

MAX_PAGE_SIZE = 200


def sessions(info: Info[Context, None]) -> AsyncSession:
    factory = info.context.resources.sessions
    if factory is None:
        raise RuntimeError("The database is not available.")
    return factory()


@strawberry.type(name="PipelineRun")
class PipelineRunType:
    id: strawberry.ID
    document_id: strawberry.ID
    status: RunStatusEnum  # type: ignore[valid-type]
    config: JSON
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @strawberry.field(description="Every persisted event of the run, in order, for replay.")
    async def events(self, info: Info[Context, None]) -> list[PipelineEventType]:
        async with sessions(info) as session:
            rows = await session.scalars(
                select(StageEvent)
                .where(StageEvent.run_id == uuid.UUID(self.id))
                .order_by(StageEvent.id)
            )
            return [PipelineEventType.from_model(e) for e in rows]

    @classmethod
    def from_model(cls, run: PipelineRun) -> "PipelineRunType":
        return cls(
            id=strawberry.ID(str(run.id)),
            document_id=strawberry.ID(str(run.document_id)),
            status=run.status,
            config=JSON(run.config),
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
        )


@strawberry.type(name="Document")
class DocumentType:
    id: strawberry.ID
    filename: str
    page_count: int | None
    status: DocumentStatusEnum  # type: ignore[valid-type]
    graph_status: Annotated["GraphStatusEnum", strawberry.lazy("app.api.graphql.graph")]  # type: ignore[valid-type]
    created_at: datetime

    @strawberry.field
    async def chunk_count(
        self,
        info: Info[Context, None],
        strategy: ChunkStrategyEnum,  # type: ignore[valid-type]
    ) -> int:
        async with sessions(info) as session:
            count = await session.scalar(
                select(func.count())
                .select_from(Chunk)
                .where(Chunk.document_id == uuid.UUID(self.id), Chunk.strategy == strategy)
            )
            return count or 0

    @strawberry.field
    async def chunks(
        self,
        info: Info[Context, None],
        strategy: ChunkStrategyEnum,  # type: ignore[valid-type]
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChunkType]:
        async with sessions(info) as session:
            rows = await session.scalars(
                select(Chunk)
                .where(Chunk.document_id == uuid.UUID(self.id), Chunk.strategy == strategy)
                .order_by(Chunk.ordinal)
                .offset(max(offset, 0))
                .limit(min(max(limit, 1), MAX_PAGE_SIZE))
            )
            return [ChunkType.from_model(c) for c in rows]

    @strawberry.field(description="Runs of this document, newest first.")
    async def runs(self, info: Info[Context, None]) -> list[PipelineRunType]:
        async with sessions(info) as session:
            rows = await session.scalars(
                select(PipelineRun)
                .where(PipelineRun.document_id == uuid.UUID(self.id))
                .order_by(PipelineRun.created_at.desc())
            )
            return [PipelineRunType.from_model(r) for r in rows]

    @strawberry.field(description="Questions asked about this document, newest first.")
    async def questions(
        self, info: Info[Context, None], limit: int = 20
    ) -> list[Annotated["QuestionType", strawberry.lazy("app.api.graphql.questions")]]:
        from app.api.graphql.questions import resolve_document_questions

        return await resolve_document_questions(info, uuid.UUID(self.id), limit)

    @strawberry.field(description="The document's knowledge graph in Neo4j.")
    def graph(self) -> Annotated["KnowledgeGraph", strawberry.lazy("app.api.graphql.graph")]:
        from app.api.graphql.graph import KnowledgeGraph

        return KnowledgeGraph(document_id=self.id, status=self.graph_status)

    @classmethod
    def from_model(cls, document: Document) -> "DocumentType":
        return cls(
            id=strawberry.ID(str(document.id)),
            filename=document.filename,
            page_count=document.page_count,
            status=document.status,
            graph_status=document.graph_status,
            created_at=document.created_at,
        )


async def resolve_documents(info: Info[Context, None], limit: int = 50) -> list[DocumentType]:
    async with sessions(info) as session:
        rows = await session.scalars(
            select(Document)
            .order_by(Document.created_at.desc())
            .limit(min(max(limit, 1), MAX_PAGE_SIZE))
        )
        return [DocumentType.from_model(d) for d in rows]


async def resolve_document(info: Info[Context, None], id: strawberry.ID) -> DocumentType | None:
    async with sessions(info) as session:
        document = await session.get(Document, uuid.UUID(str(id)))
        return DocumentType.from_model(document) if document else None


async def resolve_run(info: Info[Context, None], id: strawberry.ID) -> PipelineRunType | None:
    async with sessions(info) as session:
        run = await session.get(PipelineRun, uuid.UUID(str(id)))
        return PipelineRunType.from_model(run) if run else None


__all__ = [
    "ChunkStrategy",
    "DocumentType",
    "PipelineRunType",
    "resolve_document",
    "resolve_documents",
    "resolve_run",
]
