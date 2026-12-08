"""The graph stages end to end: Postgres chunks, a scripted LLM, real Neo4j."""

import re
import uuid
from pathlib import Path
from typing import Any

import pytest
from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import Document, DocumentStatus, GraphStatus, PipelineRun, RunStatus, StageEvent
from app.graph import store
from app.pipeline.events import Stage
from app.services.documents import start_run
from app.workers.settings import run_pipeline
from tests.db import db  # noqa: F401  (fixture)
from tests.fakes import FakeChat, FakeEmbedder, FakeQueue
from tests.graphdb import neo4j  # noqa: F401  (fixture)
from tests.pdfs import write_sample_pdf

Sessions = async_sessionmaker[AsyncSession]

# The sample PDF has "Section 1..3"; the scripted model links each section to RAG.
ENTITY = re.compile(r"Section: .*?(Section \d)")


def scripted(system: str, user: str) -> dict[str, Any]:
    if "knowledge graph from one passage" in system:
        match = ENTITY.search(user)
        section = match.group(1) if match else "Introduction"
        return {
            "entities": [
                {"name": section, "type": "concept", "description": f"{section} of the test."},
                {"name": "Retrieval augmented generation", "type": "method", "description": "RAG."},
                {"name": "RAG", "type": "method", "description": "Grounds answers in documents."},
                {"name": "Language model", "type": "technology", "description": "Writes text."},
            ],
            "relations": [
                {"source": section, "target": "RAG", "description": "explains", "strength": 6},
                {
                    "source": "RAG",
                    "target": "Language model",
                    "description": "grounds",
                    "strength": 9,
                },
            ],
        }
    return {
        "title": "Grounded generation",
        "summary": "RAG and models.",
        "findings": [],
        "rating": 8,
    }


async def run_with_graph(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
    chat: FakeChat,
) -> tuple[uuid.UUID, bool]:
    settings = Settings(environment="test", storage_dir=str(tmp_path), embed_batch_size=8)
    pdf = write_sample_pdf(tmp_path / "sample.pdf")
    sha = uuid.uuid4().hex + uuid.uuid4().hex
    (tmp_path / f"{sha}.pdf").write_bytes(pdf.read_bytes())
    async with db() as session:
        document = Document(filename="sample.pdf", sha256=sha)
        session.add(document)
        await session.flush()
        run = await start_run(session, FakeQueue(), settings, document)  # type: ignore[arg-type]
        document_id, run_id = document.id, run.id
    ok = await run_pipeline(
        {
            "sessions": db,
            "redis": redis,
            "embedder": FakeEmbedder(),
            "settings": settings,
            "chat": chat,
            "graph": neo4j,
        },
        str(run_id),
    )
    return document_id, ok


async def test_graph_stages_build_entities_communities_and_reports(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
) -> None:
    document_id, ok = await run_with_graph(
        db, redis, neo4j, tmp_path, FakeChat(json_reply=scripted)
    )

    assert ok
    async with db() as session:
        document = await session.get(Document, document_id)
        assert document is not None
        assert document.status is DocumentStatus.READY
        assert document.graph_status is GraphStatus.READY
        events = (await session.scalars(select(StageEvent).order_by(StageEvent.id))).all()
    completed = {e.stage: e.data for e in events if e.kind == "completed"}
    assert completed[Stage.EXTRACT_GRAPH]["failed_chunks"] == 0
    assert completed[Stage.RESOLVE_ENTITIES]["merge_reasons"]["acronym"] >= 1
    assert completed[Stage.COMMUNITIES]["algorithm"].startswith("leiden")
    assert completed[Stage.SUMMARIZE]["reports"] >= 1

    entities = await store.document_entities(neo4j, document_id)
    names = {e.name for e in entities}
    assert "Retrieval augmented generation" in names
    assert "RAG" not in names  # merged as its acronym
    rag = next(e for e in entities if e.name == "Retrieval augmented generation")
    assert rag.aliases == ["RAG"]
    assert rag.chunk_ids and rag.community_ids
    relations = await store.document_relations(neo4j, document_id)
    assert any(r.weight >= 9 for r in relations)
    communities = await store.document_communities(neo4j, document_id)
    assert any(c.title == "Grounded generation" for c in communities)

    [vector] = await FakeEmbedder().embed(["Retrieval augmented generation (method): RAG."])
    nearest = await store.similar_entities(neo4j, document_id, vector, 3)
    assert nearest[0].name == "Retrieval augmented generation"
    assert nearest[0].score == pytest.approx(1.0, abs=1e-3)

    # A second run replaces the graph instead of duplicating it.
    await store.delete_document_graph(neo4j, document_id)
    assert await store.document_entities(neo4j, document_id) == []


async def test_a_failing_model_fails_the_graph_but_keeps_vector_answers(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
) -> None:
    def broken(system: str, user: str) -> dict[str, Any]:
        raise RuntimeError("model offline")

    document_id, ok = await run_with_graph(db, redis, neo4j, tmp_path, FakeChat(json_reply=broken))

    assert not ok
    async with db() as session:
        document = await session.get(Document, document_id)
        run = await session.scalar(
            select(PipelineRun).where(PipelineRun.document_id == document_id)
        )
    assert document is not None and run is not None
    assert document.status is DocumentStatus.READY
    assert document.graph_status is GraphStatus.FAILED
    assert run.status is RunStatus.FAILED
