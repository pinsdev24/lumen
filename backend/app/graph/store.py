"""Neo4j access for the knowledge graph.

Graph model:
  (:Document {id, filename})
  (:Chunk {id, document_id})-[:PART_OF]->(:Document)
  (:Entity {id, document_id, name, type, description, aliases, mentions, embedding})
  (:Entity)-[:MENTIONED_IN]->(:Chunk)
  (:Entity)-[:RELATED {id, description, weight, chunk_ids}]->(:Entity)
  (:Entity)-[:IN_COMMUNITY]->(:Community {id, document_id, level, title, summary, ...})
  (:Community)-[:PARENT]->(:Community)

Chunk nodes carry only the Postgres chunk id: text, pages and boxes stay in Postgres,
and GraphQL resolves them from there, so graph answers cite passages exactly like
vector answers. Entity embeddings sit in a Neo4j vector index for local search.
"""

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase

from app.graph.communities import Community
from app.graph.resolution import Entity, Relation

BATCH = 500


def schema_statements(dimensions: int) -> tuple[str, ...]:
    """Constraints and the entity vector index, sized to the embedding model."""
    return (
        "CREATE CONSTRAINT document_id IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE",
        "CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (c:Chunk) REQUIRE c.id IS UNIQUE",
        "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE",
        "CREATE CONSTRAINT community_id IF NOT EXISTS FOR (c:Community) REQUIRE c.id IS UNIQUE",
        "CREATE INDEX entity_document IF NOT EXISTS FOR (e:Entity) ON (e.document_id)",
        "CREATE INDEX community_document IF NOT EXISTS FOR (c:Community) ON (c.document_id)",
        "CREATE VECTOR INDEX entity_embedding IF NOT EXISTS FOR (e:Entity) ON e.embedding "
        f"OPTIONS {{indexConfig: {{`vector.dimensions`: {dimensions}, "
        "`vector.similarity_function`: 'cosine'}}",
    )


def make_driver(uri: str, user: str, password: str) -> AsyncDriver:
    """Async Neo4j driver."""
    return AsyncGraphDatabase.driver(uri, auth=(user, password))


async def ensure_schema(driver: AsyncDriver, dimensions: int = 768) -> None:
    """Idempotently create constraints and indexes. Safe to run on every start."""
    async with driver.session() as session:
        for statement in schema_statements(dimensions):
            await session.run(statement)


async def _run(driver: AsyncDriver, query: str, **params: Any) -> list[dict[str, Any]]:
    async with driver.session() as session:
        result = await session.run(query, params)
        return [record.data() async for record in result]


def _batches(rows: Sequence[dict[str, Any]]) -> list[Sequence[dict[str, Any]]]:
    return [rows[i : i + BATCH] for i in range(0, len(rows), BATCH)]


async def delete_document_graph(driver: AsyncDriver, document_id: uuid.UUID) -> None:
    """Remove a document's entities and communities before it is rebuilt."""
    doc = str(document_id)
    await _run(driver, "MATCH (c:Community {document_id: $doc}) DETACH DELETE c", doc=doc)
    await _run(driver, "MATCH (e:Entity {document_id: $doc}) DETACH DELETE e", doc=doc)
    await _run(driver, "MATCH (c:Chunk {document_id: $doc}) DETACH DELETE c", doc=doc)


async def write_entities(
    driver: AsyncDriver,
    document_id: uuid.UUID,
    filename: str,
    entities: list[Entity],
    relations: list[Relation],
) -> None:
    """Replace the document's graph with these entities and relations."""
    doc = str(document_id)
    await delete_document_graph(driver, document_id)
    await _run(
        driver,
        "MERGE (d:Document {id: $doc}) SET d.filename = $filename",
        doc=doc,
        filename=filename,
    )
    chunk_ids = sorted({str(c) for e in entities for c in e.chunk_ids})
    for batch in _batches([{"id": c} for c in chunk_ids]):
        await _run(
            driver,
            """
            MATCH (d:Document {id: $doc})
            UNWIND $rows AS row
            MERGE (c:Chunk {id: row.id}) SET c.document_id = $doc
            MERGE (c)-[:PART_OF]->(d)
            """,
            doc=doc,
            rows=list(batch),
        )
    entity_rows = [
        {
            "id": str(e.id),
            "name": e.name,
            "type": e.type,
            "description": e.description,
            "aliases": e.aliases,
            "mentions": e.mentions,
            "embedding": e.embedding,
            "chunk_ids": [str(c) for c in e.chunk_ids],
        }
        for e in entities
    ]
    for batch in _batches(entity_rows):
        await _run(
            driver,
            """
            UNWIND $rows AS row
            CREATE (e:Entity {
                id: row.id, document_id: $doc, name: row.name, type: row.type,
                description: row.description, aliases: row.aliases, mentions: row.mentions
            })
            WITH e, row
            CALL db.create.setNodeVectorProperty(e, 'embedding', row.embedding)
            WITH e, row
            UNWIND row.chunk_ids AS chunk_id
            MATCH (c:Chunk {id: chunk_id})
            CREATE (e)-[:MENTIONED_IN]->(c)
            """,
            doc=doc,
            rows=list(batch),
        )
    relation_rows = [
        {
            "id": str(r.id),
            "source": str(r.source_id),
            "target": str(r.target_id),
            "description": r.description,
            "weight": r.weight,
            "chunk_ids": [str(c) for c in r.chunk_ids],
        }
        for r in relations
    ]
    for batch in _batches(relation_rows):
        await _run(
            driver,
            """
            UNWIND $rows AS row
            MATCH (a:Entity {id: row.source}), (b:Entity {id: row.target})
            CREATE (a)-[:RELATED {
                id: row.id, description: row.description, weight: row.weight,
                chunk_ids: row.chunk_ids
            }]->(b)
            """,
            rows=list(batch),
        )


async def write_communities(
    driver: AsyncDriver, document_id: uuid.UUID, communities: list[Community]
) -> None:
    """Replace a document's communities and link them to their entities and parents."""
    doc = str(document_id)
    await _run(driver, "MATCH (c:Community {document_id: $doc}) DETACH DELETE c", doc=doc)
    rows = [_community_row(c) for c in communities]
    for batch in _batches(rows):
        await _run(
            driver,
            """
            UNWIND $rows AS row
            CREATE (c:Community {
                id: row.id, document_id: $doc, level: row.level, title: row.title,
                summary: row.summary, findings: row.findings, rating: row.rating,
                weight: row.weight, size: size(row.entity_ids)
            })
            WITH c, row
            UNWIND row.entity_ids AS entity_id
            MATCH (e:Entity {id: entity_id})
            CREATE (e)-[:IN_COMMUNITY]->(c)
            """,
            doc=doc,
            rows=list(batch),
        )
    parents = [{"id": str(c.id), "parent": str(c.parent_id)} for c in communities if c.parent_id]
    if parents:
        await _run(
            driver,
            """
            UNWIND $rows AS row
            MATCH (c:Community {id: row.id}), (p:Community {id: row.parent})
            CREATE (c)-[:PARENT]->(p)
            """,
            rows=parents,
        )


def _community_row(c: Community) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "level": c.level,
        "title": c.title,
        "summary": c.summary,
        "findings": json.dumps(c.findings),
        "rating": c.rating,
        "weight": c.weight,
        "entity_ids": [str(e) for e in c.entity_ids],
    }


async def update_reports(driver: AsyncDriver, communities: list[Community]) -> None:
    """Store titles, summaries, findings and ratings once the reports are written."""
    rows = [_community_row(c) for c in communities]
    for batch in _batches(rows):
        await _run(
            driver,
            """
            UNWIND $rows AS row
            MATCH (c:Community {id: row.id})
            SET c.title = row.title, c.summary = row.summary, c.findings = row.findings,
                c.rating = row.rating
            """,
            rows=list(batch),
        )


# Reads -----------------------------------------------------------------------------


@dataclass(slots=True)
class EntityRecord:
    """An entity as read back from Neo4j."""

    id: str
    name: str
    type: str
    description: str
    aliases: list[str]
    mentions: int
    degree: int
    community_ids: list[str]
    chunk_ids: list[str]
    score: float | None = None


@dataclass(slots=True)
class RelationRecord:
    """A relation as read back from Neo4j."""

    id: str
    source_id: str
    target_id: str
    description: str
    weight: float
    chunk_ids: list[str]


@dataclass(slots=True)
class CommunityRecord:
    """A community and its report as read back from Neo4j."""

    id: str
    level: int
    title: str
    summary: str
    findings: list[dict[str, str]]
    rating: float
    weight: float
    size: int
    parent_id: str | None
    entity_ids: list[str]


_ENTITY_FIELDS = """
    e.id AS id, e.name AS name, e.type AS type, e.description AS description,
    coalesce(e.aliases, []) AS aliases, e.mentions AS mentions,
    COUNT { (e)-[:RELATED]-() } AS degree,
    [(e)-[:IN_COMMUNITY]->(c) | c.id] AS community_ids,
    [(e)-[:MENTIONED_IN]->(ch) | ch.id] AS chunk_ids
"""


def _entity(row: dict[str, Any]) -> EntityRecord:
    return EntityRecord(
        id=row["id"],
        name=row["name"],
        type=row["type"],
        description=row["description"] or "",
        aliases=list(row["aliases"]),
        mentions=int(row["mentions"] or 0),
        degree=int(row["degree"]),
        community_ids=list(row["community_ids"]),
        chunk_ids=list(row["chunk_ids"]),
        score=row.get("score"),
    )


def _relation(row: dict[str, Any]) -> RelationRecord:
    return RelationRecord(
        id=row["id"],
        source_id=row["source"],
        target_id=row["target"],
        description=row["description"] or "",
        weight=float(row["weight"] or 0),
        chunk_ids=list(row["chunk_ids"] or []),
    )


def _community(row: dict[str, Any]) -> CommunityRecord:
    return CommunityRecord(
        id=row["id"],
        level=int(row["level"]),
        title=row["title"] or "",
        summary=row["summary"] or "",
        findings=json.loads(row["findings"] or "[]"),
        rating=float(row["rating"] or 0),
        weight=float(row["weight"] or 0),
        size=int(row["size"] or 0),
        parent_id=row["parent_id"],
        entity_ids=list(row["entity_ids"]),
    )


_COMMUNITY_FIELDS = """
    c.id AS id, c.level AS level, c.title AS title, c.summary AS summary,
    c.findings AS findings, c.rating AS rating, c.weight AS weight, c.size AS size,
    head([(c)-[:PARENT]->(p) | p.id]) AS parent_id,
    [(e)-[:IN_COMMUNITY]->(c) | e.id] AS entity_ids
"""


async def document_entities(driver: AsyncDriver, document_id: uuid.UUID) -> list[EntityRecord]:
    """Every entity of a document."""
    rows = await _run(
        driver,
        f"MATCH (e:Entity {{document_id: $doc}}) RETURN {_ENTITY_FIELDS} "
        "ORDER BY e.mentions DESC, e.name",
        doc=str(document_id),
    )
    return [_entity(r) for r in rows]


async def document_relations(driver: AsyncDriver, document_id: uuid.UUID) -> list[RelationRecord]:
    """Every relation between a document's entities."""
    rows = await _run(
        driver,
        """
        MATCH (a:Entity {document_id: $doc})-[r:RELATED]->(b:Entity)
        RETURN r.id AS id, a.id AS source, b.id AS target, r.description AS description,
               r.weight AS weight, r.chunk_ids AS chunk_ids
        ORDER BY r.weight DESC
        """,
        doc=str(document_id),
    )
    return [_relation(r) for r in rows]


async def document_communities(
    driver: AsyncDriver, document_id: uuid.UUID, level: int | None = None
) -> list[CommunityRecord]:
    """A document's communities, optionally at one level."""
    rows = await _run(
        driver,
        f"""
        MATCH (c:Community {{document_id: $doc}})
        WHERE $level IS NULL OR c.level = $level
        RETURN {_COMMUNITY_FIELDS}
        ORDER BY c.level, c.rating DESC, c.size DESC
        """,
        doc=str(document_id),
        level=level,
    )
    return [_community(r) for r in rows]


async def get_entities(driver: AsyncDriver, ids: Sequence[str]) -> list[EntityRecord]:
    """Entities by id."""
    rows = await _run(
        driver,
        f"MATCH (e:Entity) WHERE e.id IN $ids RETURN {_ENTITY_FIELDS}",
        ids=list(ids),
    )
    order = {i: n for n, i in enumerate(ids)}
    return sorted((_entity(r) for r in rows), key=lambda e: order.get(e.id, 0))


async def get_communities(driver: AsyncDriver, ids: Sequence[str]) -> list[CommunityRecord]:
    """Communities by id."""
    rows = await _run(
        driver,
        f"MATCH (c:Community) WHERE c.id IN $ids RETURN {_COMMUNITY_FIELDS}",
        ids=list(ids),
    )
    order = {i: n for n, i in enumerate(ids)}
    return sorted((_community(r) for r in rows), key=lambda c: order.get(c.id, 0))


async def entity_relations(driver: AsyncDriver, entity_id: str) -> list[RelationRecord]:
    """Every relation that starts or ends at one entity."""
    rows = await _run(
        driver,
        """
        MATCH (a:Entity)-[r:RELATED]->(b:Entity)
        WHERE a.id = $id OR b.id = $id
        RETURN r.id AS id, a.id AS source, b.id AS target, r.description AS description,
               r.weight AS weight, r.chunk_ids AS chunk_ids
        ORDER BY r.weight DESC
        """,
        id=entity_id,
    )
    return [_relation(r) for r in rows]


async def similar_entities(
    driver: AsyncDriver, document_id: uuid.UUID, vector: Sequence[float], k: int
) -> list[EntityRecord]:
    """Entities of one document nearest to a query vector (Neo4j vector index). The
    index spans every document, so it over-fetches and filters by document."""
    rows = await _run(
        driver,
        f"""
        CALL db.index.vector.queryNodes('entity_embedding', $fetch, $vector)
        YIELD node AS e, score
        WHERE e.document_id = $doc
        RETURN {_ENTITY_FIELDS}, score
        ORDER BY score DESC
        LIMIT $k
        """,
        doc=str(document_id),
        vector=list(vector),
        fetch=max(k * 20, 100),
        k=k,
    )
    return [_entity(r) for r in rows]


async def relations_around(
    driver: AsyncDriver, entity_ids: Sequence[str], limit: int
) -> list[RelationRecord]:
    """Relations touching any seed entity, strongest first; links between two seeds
    come before links to outside neighbours."""
    rows = await _run(
        driver,
        """
        MATCH (a:Entity)-[r:RELATED]->(b:Entity)
        WHERE a.id IN $ids OR b.id IN $ids
        WITH a, r, b, (CASE WHEN a.id IN $ids AND b.id IN $ids THEN 1 ELSE 0 END) AS inner
        RETURN r.id AS id, a.id AS source, b.id AS target, r.description AS description,
               r.weight AS weight, r.chunk_ids AS chunk_ids
        ORDER BY inner DESC, r.weight DESC
        LIMIT $limit
        """,
        ids=list(entity_ids),
        limit=limit,
    )
    return [_relation(r) for r in rows]


async def community_chunks(
    driver: AsyncDriver, community_ids: Sequence[str], per_community: int
) -> dict[str, list[tuple[str, int]]]:
    """For each community, the chunks that mention most of its entities."""
    rows = await _run(
        driver,
        """
        UNWIND $ids AS cid
        MATCH (c:Community {id: cid})<-[:IN_COMMUNITY]-(e:Entity)-[:MENTIONED_IN]->(ch:Chunk)
        WITH cid, ch.id AS chunk_id, count(DISTINCT e) AS mentions
        ORDER BY cid, mentions DESC, chunk_id
        WITH cid, collect([chunk_id, mentions])[..$n] AS chunks
        RETURN cid, chunks
        """,
        ids=list(community_ids),
        n=per_community,
    )
    return {r["cid"]: [(c[0], int(c[1])) for c in r["chunks"]] for r in rows}
