"""The graph stages end to end: Postgres chunks, a scripted LLM, real Neo4j."""

import re
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.graphql.context import AppResources
from app.config import Settings
from app.db.models import (
    AnswerMode,
    Document,
    DocumentStatus,
    GraphStatus,
    PipelineRun,
    Question,
    QuestionStatus,
    RunStatus,
    StageEvent,
)
from app.generation.answer import AnswerDeps, answer_question
from app.graph import store
from app.main import create_app
from app.pipeline.events import Stage
from app.services.documents import start_run
from app.services.questions import InvalidQuestion, ask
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


def scripted_with_map(system: str, user: str) -> dict[str, Any]:
    if "help answer a question about a whole document" in system:
        return {"points": [{"point": "RAG grounds a language model.", "score": 80}]}
    return scripted(system, user)


@pytest.mark.parametrize("mode", [AnswerMode.GRAPH_LOCAL, AnswerMode.GRAPH_GLOBAL])
async def test_graph_answers_cite_passages_and_keep_the_answer_path(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
    mode: AnswerMode,
) -> None:
    chat = FakeChat("RAG grounds the language model [1].", json_reply=scripted_with_map)
    document_id, ok = await run_with_graph(db, redis, neo4j, tmp_path, chat)
    assert ok
    async with db() as session:
        row = await ask(
            session,
            FakeQueue(),  # type: ignore[arg-type]
            Settings(environment="test"),
            document_id,
            "How does retrieval augmented generation help a language model?",
            mode=mode,
        )
    deps = AnswerDeps(
        sessions=db, redis=redis, embedder=FakeEmbedder(), reranker=None, chat=chat, graph=neo4j
    )

    assert await answer_question(deps, row.id)

    async with db() as session:
        stored = await session.get(Question, row.id)
    assert stored is not None
    assert stored.status is QuestionStatus.ANSWERED, stored.error
    assert stored.retrieval["mode"] == mode.value
    assert stored.citations and stored.citations[0]["n"] == 1
    graph = stored.retrieval["graph"]
    system, [message] = chat.prompts[-1]
    assert "Knowledge graph notes (do not cite)" in message.content
    assert "cite only the numbered passages" in system
    if mode is AnswerMode.GRAPH_LOCAL:
        assert any(e["seed"] for e in graph["entities"])
        assert graph["relations"]
        assert "entity_search" in stored.timings
    else:
        assert graph["communities"][0]["points"] == ["RAG grounds a language model."]
        assert stored.usage["input_tokens"] > 0  # map calls are counted
        assert "map" in stored.timings
    await store.delete_document_graph(neo4j, document_id)


async def test_graph_answers_need_a_ready_graph(
    db: Sessions,  # noqa: F811
) -> None:
    async with db() as session:
        document = Document(filename="x.pdf", sha256="c" * 64, status=DocumentStatus.READY)
        session.add(document)
        await session.commit()
        with pytest.raises(InvalidQuestion, match="graph answers need it ready"):
            await ask(
                session,
                FakeQueue(),  # type: ignore[arg-type]
                Settings(environment="test"),
                document.id,
                "Themes?",
                mode=AnswerMode.GRAPH_GLOBAL,
            )


async def test_graphql_walks_from_document_to_communities_entities_and_passages(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
) -> None:
    document_id, ok = await run_with_graph(
        db, redis, neo4j, tmp_path, FakeChat(json_reply=scripted)
    )
    assert ok
    settings = Settings(environment="test", storage_dir=str(tmp_path))
    app = create_app(settings, use_lifespan=False)
    app.state.resources = AppResources(
        settings=settings,
        redis=redis,
        queue=None,
        health_checks={},
        sessions=db,
        graph=neo4j,
    )
    query = """
      query ($id: ID!) {
        document(id: $id) {
          graphStatus
          graph {
            entities { id name degree communityIds }
            relations { sourceId targetId weight }
            communities(level: 0) {
              title size
              entities(limit: 3) {
                name aliases
                relations { direction other { name } }
                sourceChunks { pageStart headingPath }
              }
            }
          }
        }
      }
    """
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/graphql", json={"query": query, "variables": {"id": str(document_id)}}
        )
    body = response.json()
    assert "errors" not in body, body
    document = body["data"]["document"]
    assert document["graphStatus"] == "READY"
    assert len(document["graph"]["entities"]) >= 3
    members = [e for c in document["graph"]["communities"] for e in c["entities"]]
    rag = next(e for e in members if e["name"] == "Retrieval augmented generation")
    assert rag["aliases"] == ["RAG"]
    assert {r["other"]["name"] for r in rag["relations"]} >= {"Language model"}
    assert rag["sourceChunks"][0]["pageStart"] >= 1
    await store.delete_document_graph(neo4j, document_id)


def routed_to(kind: str) -> Any:
    def reply(system: str, user: str) -> dict[str, Any]:
        if "route questions about one document" in system:
            return {"type": kind, "reason": f"Scripted as {kind}."}
        return scripted_with_map(system, user)

    return reply


TWO_ENTITIES = "How does RAG help a language model?"


@pytest.mark.parametrize(
    ("kind", "mode", "question", "entities", "stored_type"),
    [
        ("theme", AnswerMode.GRAPH_GLOBAL, "What are the main ideas about RAG?", ["RAG"], "theme"),
        ("multi_hop", AnswerMode.GRAPH_LOCAL, TWO_ENTITIES, ["RAG", "Language model"], None),
        ("mixed", AnswerMode.FUSED, TWO_ENTITIES, ["RAG", "Language model"], None),
        ("fact", AnswerMode.VECTOR, "When was RAG first described?", ["RAG"], None),
        # The rules contradict the model (two named entities): hedged to fused.
        ("fact", AnswerMode.FUSED, TWO_ENTITIES, ["RAG", "Language model"], "mixed"),
    ],
)
async def test_auto_questions_are_routed_and_the_route_is_kept(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
    kind: str,
    mode: AnswerMode,
    question: str,
    entities: list[str],
    stored_type: str | None,
) -> None:
    chat = FakeChat("RAG grounds the language model [1].", json_reply=routed_to(kind))
    document_id, ok = await run_with_graph(db, redis, neo4j, tmp_path, chat)
    assert ok
    async with db() as session:
        row = await ask(
            session,
            FakeQueue(),  # type: ignore[arg-type]
            Settings(environment="test"),
            document_id,
            question,
        )
    assert row.mode is AnswerMode.AUTO
    deps = AnswerDeps(
        sessions=db, redis=redis, embedder=FakeEmbedder(), reranker=None, chat=chat, graph=neo4j
    )

    assert await answer_question(deps, row.id)

    async with db() as session:
        stored = await session.get(Question, row.id)
    assert stored is not None
    assert stored.status is QuestionStatus.ANSWERED, stored.error
    assert stored.mode is mode
    assert stored.retrieval["mode"] == mode.value
    assert stored.route["requested"] == "auto"
    assert stored.route["method"] == "model"
    assert stored.route["question_type"] == (stored_type or kind)
    assert stored.route["signals"]["entities"] == entities
    assert "route" in stored.timings
    _, user = next(p for p in chat.json_prompts if "Signals:" in p[1])
    assert f"graph entities named: {', '.join(entities)}" in user
    await store.delete_document_graph(neo4j, document_id)


async def test_fused_answers_merge_vector_and_graph_passages(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
) -> None:
    chat = FakeChat("RAG grounds the language model [1].", json_reply=scripted)
    document_id, ok = await run_with_graph(db, redis, neo4j, tmp_path, chat)
    assert ok
    async with db() as session:
        row = await ask(
            session,
            FakeQueue(),  # type: ignore[arg-type]
            Settings(environment="test"),
            document_id,
            "How does retrieval augmented generation help a language model?",
            mode=AnswerMode.FUSED,
        )
    deps = AnswerDeps(
        sessions=db,
        redis=redis,
        embedder=FakeEmbedder(),
        reranker=None,
        chat=chat,
        graph=neo4j,
        top_k=3,
    )

    assert await answer_question(deps, row.id)

    async with db() as session:
        stored = await session.get(Question, row.id)
    assert stored is not None
    assert stored.status is QuestionStatus.ANSWERED, stored.error
    assert stored.route["method"] == "user"
    retrieval = stored.retrieval
    candidates = retrieval["candidates"]
    assert [c["fused_rank"] for c in candidates] == list(range(1, len(candidates) + 1))
    assert len(retrieval["selected"]) == 3
    assert any(c["vector_rank"] for c in candidates)
    assert any(c["graph_rank"] for c in candidates)
    both = [c for c in candidates if c["vector_rank"] and c["graph_rank"]]
    if both:  # found by both lists: ranks above anything found by one alone
        assert candidates[0]["vector_rank"] and candidates[0]["graph_rank"]
    assert retrieval["graph"]["entities"]
    assert retrieval["params"]["rrf_k"] == 60
    assert {"fuse", "entity_search", "dense"} <= set(stored.timings)
    _, [message] = chat.prompts[-1]
    assert "Knowledge graph notes (do not cite)" in message.content
    await store.delete_document_graph(neo4j, document_id)


async def test_compare_asks_once_per_mode_and_graphql_returns_the_comparison(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
) -> None:
    chat = FakeChat("RAG grounds the language model [1].", json_reply=routed_to("theme"))
    document_id, ok = await run_with_graph(db, redis, neo4j, tmp_path, chat)
    assert ok
    settings = Settings(environment="test", storage_dir=str(tmp_path))
    queue = FakeQueue()
    app = create_app(settings, use_lifespan=False)
    app.state.resources = AppResources(
        settings=settings,
        redis=redis,
        queue=queue,  # type: ignore[arg-type]
        health_checks={},
        sessions=db,
        graph=neo4j,
    )
    mutation = """
      mutation ($id: ID!, $modes: [AnswerMode!]!) {
        compareQuestion(documentId: $id, question: "What is RAG about?", modes: $modes) {
          id questions { id mode comparisonId }
        }
      }
    """
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        too_few = await client.post(
            "/graphql",
            json={"query": mutation, "variables": {"id": str(document_id), "modes": ["VECTOR"]}},
        )
        assert "between 2 and 4" in too_few.json()["errors"][0]["message"]
        response = await client.post(
            "/graphql",
            json={
                "query": mutation,
                "variables": {"id": str(document_id), "modes": ["AUTO", "VECTOR", "FUSED"]},
            },
        )
        body = response.json()
        assert "errors" not in body, body
        comparison = body["data"]["compareQuestion"]
        assert [q["mode"] for q in comparison["questions"]] == ["AUTO", "VECTOR", "FUSED"]
        assert {q["comparisonId"] for q in comparison["questions"]} == {comparison["id"]}
        assert len(queue.jobs) == 3

        deps = AnswerDeps(
            sessions=db, redis=redis, embedder=FakeEmbedder(), reranker=None, chat=chat, graph=neo4j
        )
        for question in comparison["questions"]:
            assert await answer_question(deps, uuid.UUID(question["id"]))

        query = """
          query ($id: ID!) {
            comparison(id: $id) {
              questions {
                mode status
                route { requested mode questionType method reason signals { entities } }
                candidates { vectorRank graphRank }
              }
            }
          }
        """
        response = await client.post(
            "/graphql", json={"query": query, "variables": {"id": comparison["id"]}}
        )
    body = response.json()
    assert "errors" not in body, body
    questions = body["data"]["comparison"]["questions"]
    assert [q["status"] for q in questions] == ["ANSWERED"] * 3
    auto = questions[0]
    assert auto["route"]["requested"] == "AUTO"
    assert auto["mode"] == "GRAPH_GLOBAL"
    assert auto["route"]["questionType"] == "theme"
    assert questions[1]["route"]["method"] == "user"
    assert any(c["graphRank"] for c in questions[2]["candidates"])
    await store.delete_document_graph(neo4j, document_id)


async def test_an_answer_is_one_trace_with_route_retrieval_and_generation_spans(
    db: Sessions,  # noqa: F811
    redis: Redis,
    neo4j: AsyncDriver,  # noqa: F811
    tmp_path: Path,
) -> None:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    chat = FakeChat("RAG grounds the language model [1].", json_reply=routed_to("mixed"))
    document_id, ok = await run_with_graph(db, redis, neo4j, tmp_path, chat)
    assert ok
    stages = {s.name for s in exporter.get_finished_spans()}
    assert {"pipeline_run", "stage.parse", "stage.extract_graph"} <= stages
    exporter.clear()
    async with db() as session:
        row = await ask(
            session,
            FakeQueue(),  # type: ignore[arg-type]
            Settings(environment="test"),
            document_id,
            "How does RAG help a language model?",
        )
    deps = AnswerDeps(
        sessions=db, redis=redis, embedder=FakeEmbedder(), reranker=None, chat=chat, graph=neo4j
    )
    assert await answer_question(deps, row.id)

    spans = {s.name: s for s in exporter.get_finished_spans()}
    assert {
        "answer_question",
        "route",
        "retrieve",
        "retrieve.vector",
        "retrieve.graph_local",
        "generate",
    } <= set(spans)
    root = spans["answer_question"]
    assert root.attributes is not None
    assert root.attributes["lumen.mode"] == "fused"
    assert root.attributes["lumen.route.question_type"] == "mixed"
    assert "lumen.timing_ms.total" in root.attributes
    trace_ids = {s.context.trace_id for s in spans.values() if s.context}
    assert len(trace_ids) == 1
    assert spans["retrieve.vector"].parent is not None
    assert spans["retrieve.vector"].parent.span_id == spans["retrieve"].context.span_id
    generate = spans["generate"].attributes or {}
    assert generate["gen_ai.request.model"] == chat.model
    await store.delete_document_graph(neo4j, document_id)
