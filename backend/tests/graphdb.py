"""Real-Neo4j fixture. Skips when Neo4j is unreachable, unless LUMEN_REQUIRE_DB=1."""

import os
from collections.abc import AsyncIterator

import pytest
from neo4j import AsyncDriver
from neo4j.exceptions import Neo4jError, ServiceUnavailable

from app.graph.store import ensure_schema, make_driver

NEO4J_URI = os.environ.get("TEST_NEO4J_URI", "bolt://localhost:7687")
NEO4J_PASSWORD = os.environ.get("TEST_NEO4J_PASSWORD", "lumen-dev-password")


@pytest.fixture
async def neo4j() -> AsyncIterator[AsyncDriver]:
    driver = make_driver(NEO4J_URI, "neo4j", NEO4J_PASSWORD)
    try:
        await driver.verify_connectivity()
        await ensure_schema(driver, 768)
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        await driver.close()
        if os.environ.get("LUMEN_REQUIRE_DB") == "1":
            raise
        pytest.skip(f"Neo4j not available: {exc}")
    yield driver
    await driver.close()
