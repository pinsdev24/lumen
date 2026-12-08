"""GraphQL types for the knowledge graph.

This is where GraphQL earns its place: one query walks from a document to its
communities, their entities, each entity's relations and neighbours, and down to the
source passages, although entities live in Neo4j and passages in Postgres.
"""

import enum
import uuid
from typing import Annotated

import strawberry
from neo4j import AsyncDriver
from sqlalchemy import select
from strawberry.types import Info

from app.api.graphql.context import Context
from app.api.graphql.documents import sessions
from app.api.graphql.types import ChunkType
from app.db.models import Chunk, GraphStatus
from app.graph import store

GraphStatusEnum = strawberry.enum(GraphStatus, name="GraphStatus")


def driver(info: Info[Context, None]) -> AsyncDriver:
    graph = info.context.resources.graph
    if graph is None:
        raise RuntimeError("Neo4j is not available.")
    return graph


@strawberry.enum
class Direction(enum.Enum):
    OUTGOING = "outgoing"
    INCOMING = "incoming"


@strawberry.type
class Finding:
    summary: str
    explanation: str


@strawberry.type(name="Relation")
class RelationType:
    id: strawberry.ID
    source_id: strawberry.ID
    target_id: strawberry.ID
    description: str
    weight: float
    chunk_ids: list[strawberry.ID]

    @classmethod
    def from_record(cls, r: store.RelationRecord) -> "RelationType":
        return cls(
            id=strawberry.ID(r.id),
            source_id=strawberry.ID(r.source_id),
            target_id=strawberry.ID(r.target_id),
            description=r.description,
            weight=r.weight,
            chunk_ids=[strawberry.ID(c) for c in r.chunk_ids],
        )


async def _chunks(info: Info[Context, None], ids: list[str]) -> list[ChunkType]:
    if not ids:
        return []
    async with sessions(info) as session:
        rows = await session.scalars(
            select(Chunk).where(Chunk.id.in_([uuid.UUID(i) for i in ids])).order_by(Chunk.ordinal)
        )
        return [ChunkType.from_model(c) for c in rows]


@strawberry.type(name="Entity")
class EntityType:
    id: strawberry.ID
    name: str
    type: str
    description: str
    aliases: list[str]
    mentions: int = strawberry.field(description="Mentions across chunks, after resolution.")
    degree: int
    community_ids: list[strawberry.ID]
    chunk_ids: list[strawberry.ID]

    @strawberry.field(description="Relations to other entities, strongest first.")
    async def relations(self, info: Info[Context, None]) -> list["EntityRelation"]:
        records = await store.entity_relations(driver(info), self.id)
        others = {
            e.id: e
            for e in await store.get_entities(
                driver(info),
                [r.target_id if r.source_id == self.id else r.source_id for r in records],
            )
        }
        result = []
        for r in records:
            outgoing = r.source_id == self.id
            other = others.get(r.target_id if outgoing else r.source_id)
            if other is not None:
                result.append(
                    EntityRelation(
                        relation=RelationType.from_record(r),
                        direction=Direction.OUTGOING if outgoing else Direction.INCOMING,
                        other=EntityType.from_record(other),
                    )
                )
        return result

    @strawberry.field
    async def communities(self, info: Info[Context, None]) -> list["CommunityType"]:
        records = await store.get_communities(driver(info), [str(c) for c in self.community_ids])
        return [CommunityType.from_record(c) for c in sorted(records, key=lambda c: c.level)]

    @strawberry.field(description="The passages this entity was extracted from (Postgres).")
    async def source_chunks(self, info: Info[Context, None]) -> list[ChunkType]:
        return await _chunks(info, [str(c) for c in self.chunk_ids])

    @classmethod
    def from_record(cls, e: store.EntityRecord) -> "EntityType":
        return cls(
            id=strawberry.ID(e.id),
            name=e.name,
            type=e.type,
            description=e.description,
            aliases=e.aliases,
            mentions=e.mentions,
            degree=e.degree,
            community_ids=[strawberry.ID(c) for c in e.community_ids],
            chunk_ids=[strawberry.ID(c) for c in e.chunk_ids],
        )


@strawberry.type
class EntityRelation:
    relation: RelationType
    direction: Direction
    other: EntityType


@strawberry.type(name="Community")
class CommunityType:
    id: strawberry.ID
    level: int
    title: str
    summary: str
    findings: list[Finding]
    rating: float
    weight: float
    size: int
    parent_id: strawberry.ID | None
    entity_ids: list[strawberry.ID]

    @strawberry.field(description="Member entities, most mentioned first.")
    async def entities(self, info: Info[Context, None], limit: int = 50) -> list[EntityType]:
        records = await store.get_entities(driver(info), [str(i) for i in self.entity_ids])
        ranked = sorted(records, key=lambda e: (-e.mentions, e.name))[: max(limit, 1)]
        return [EntityType.from_record(e) for e in ranked]

    @strawberry.field
    async def parent(self, info: Info[Context, None]) -> "CommunityType | None":
        if self.parent_id is None:
            return None
        records = await store.get_communities(driver(info), [str(self.parent_id)])
        return CommunityType.from_record(records[0]) if records else None

    @classmethod
    def from_record(cls, c: store.CommunityRecord) -> "CommunityType":
        return cls(
            id=strawberry.ID(c.id),
            level=c.level,
            title=c.title,
            summary=c.summary,
            findings=[
                Finding(summary=f.get("summary", ""), explanation=f.get("explanation", ""))
                for f in c.findings
            ],
            rating=c.rating,
            weight=c.weight,
            size=c.size,
            parent_id=strawberry.ID(c.parent_id) if c.parent_id else None,
            entity_ids=[strawberry.ID(i) for i in c.entity_ids],
        )


@strawberry.type
class KnowledgeGraph:
    document_id: strawberry.ID
    status: GraphStatusEnum  # type: ignore[valid-type]

    @strawberry.field(description="Every entity, most mentioned first.")
    async def entities(self, info: Info[Context, None]) -> list[EntityType]:
        if self.status is not GraphStatus.READY and self.status is not GraphStatus.BUILDING:
            return []
        records = await store.document_entities(driver(info), uuid.UUID(self.document_id))
        return [EntityType.from_record(e) for e in records]

    @strawberry.field(description="Every relation, strongest first.")
    async def relations(self, info: Info[Context, None]) -> list[RelationType]:
        if self.status is not GraphStatus.READY and self.status is not GraphStatus.BUILDING:
            return []
        records = await store.document_relations(driver(info), uuid.UUID(self.document_id))
        return [RelationType.from_record(r) for r in records]

    @strawberry.field(description="Communities, coarse level last; filter with level.")
    async def communities(
        self, info: Info[Context, None], level: int | None = None
    ) -> list[CommunityType]:
        if self.status is not GraphStatus.READY and self.status is not GraphStatus.BUILDING:
            return []
        records = await store.document_communities(driver(info), uuid.UUID(self.document_id), level)
        return [CommunityType.from_record(c) for c in records]


async def resolve_entity(info: Info[Context, None], id: strawberry.ID) -> EntityType | None:
    records = await store.get_entities(driver(info), [str(id)])
    return EntityType.from_record(records[0]) if records else None


async def resolve_community(info: Info[Context, None], id: strawberry.ID) -> CommunityType | None:
    records = await store.get_communities(driver(info), [str(id)])
    return CommunityType.from_record(records[0]) if records else None


GraphRef = Annotated["KnowledgeGraph", strawberry.lazy("app.api.graphql.graph")]
