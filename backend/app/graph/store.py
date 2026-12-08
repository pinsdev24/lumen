"""Neo4j access for the knowledge graph.

Graph model (built from M3 on):
  (:Document {id})
  (:Entity {id, name, type, description, embedding})-[:MENTIONED_IN {chunk_id}]->(:Document)
  (:Entity)-[:RELATED {id, description, weight, chunk_ids}]->(:Entity)
  (:Entity)-[:IN_COMMUNITY]->(:Community {id, level, title, summary})
  (:Community)-[:PARENT]->(:Community)
Every entity and relation keeps the Postgres chunk ids it was extracted from, so graph
answers can cite source passages exactly like vector answers.
"""

from neo4j import AsyncDriver, AsyncGraphDatabase

CONSTRAINTS: tuple[str, ...] = (
    "CREATE CONSTRAINT document_id IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE",
    "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE",
    "CREATE CONSTRAINT community_id IF NOT EXISTS FOR (c:Community) REQUIRE c.id IS UNIQUE",
    "CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)",
)


def make_driver(uri: str, user: str, password: str) -> AsyncDriver:
    return AsyncGraphDatabase.driver(uri, auth=(user, password))


async def ensure_schema(driver: AsyncDriver) -> None:
    """Idempotently create constraints and indexes. Safe to run on every start."""
    async with driver.session() as session:
        for statement in CONSTRAINTS:
            await session.run(statement)
