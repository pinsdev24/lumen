"""Retrieval and answering against real Postgres (pgvector + full-text)."""

from pathlib import Path
from typing import Any

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.graphql.context import AppResources
from app.config import Settings
from app.db.models import Chunk, ChunkStrategy, Document, DocumentStatus, Question, QuestionStatus
from app.generation.answer import AnswerDeps, answer_question
from app.generation.events import QuestionEvent, QuestionEventKind, is_terminal, question_channel
from app.generation.prompt import NO_CONTEXT_ANSWER
from app.main import create_app
from app.pipeline.chunking import embedding_input
from app.pipeline.publisher import read_stream
from app.providers.base import ChatError
from app.retrieval.search import dense_search, keyword_search, retrieve
from app.services.questions import InvalidQuestion, ask
from tests.db import db  # noqa: F401  (fixture)
from tests.fakes import FakeChat, FakeEmbedder, FakeQueue, FakeReranker

Sessions = async_sessionmaker[AsyncSession]

TEXTS = [
    "The project budget for the hosted demo is capped at one dollar per month.",
    "Neo4j stores the knowledge graph of entities, relations and communities.",
    "Reciprocal rank fusion merges the dense ranking and the keyword ranking.",
    "The Zanzibar archive contains scanned letters from 1890.",
    "Chunks keep their heading path so answers can cite a section.",
]


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
async def document(db: Sessions, embedder: FakeEmbedder) -> Document:  # noqa: F811
    async with db() as session:
        doc = Document(filename="notes.pdf", sha256="a" * 64, status=DocumentStatus.READY)
        session.add(doc)
        await session.flush()
        heading = ["Overview"]
        vectors = await embedder.embed([embedding_input(t, heading) for t in TEXTS])
        for i, (text, vector) in enumerate(zip(TEXTS, vectors, strict=True)):
            session.add(
                Chunk(
                    document_id=doc.id,
                    strategy=ChunkStrategy.STRUCTURE,
                    ordinal=i,
                    text=text,
                    heading_path=heading,
                    page_start=i + 1,
                    page_end=i + 1,
                    bboxes=[{"page": i + 1, "x0": 10, "top": 20, "x1": 200, "bottom": 40}],
                    token_count=12,
                    embedding=vector,
                )
            )
        await session.commit()
        await session.refresh(doc)
        return doc


async def test_dense_search_ranks_the_nearest_chunk_first(
    db: Sessions,  # noqa: F811
    document: Document,
    embedder: FakeEmbedder,
) -> None:
    [query] = await embedder.embed([embedding_input(TEXTS[2], ["Overview"])])
    async with db() as session, session.begin():
        hits = await dense_search(session, document.id, ChunkStrategy.STRUCTURE, query, 3)

    assert len(hits) == 3
    assert hits[0][1] == pytest.approx(1.0)
    assert [s for _, s in hits] == sorted((s for _, s in hits), reverse=True)


async def test_keyword_search_matches_any_question_word(
    db: Sessions,  # noqa: F811
    document: Document,
) -> None:
    async with db() as session:
        hits = await keyword_search(
            session, document.id, ChunkStrategy.STRUCTURE, "What is in the Zanzibar archive?", 10
        )
        nothing = await keyword_search(session, document.id, ChunkStrategy.STRUCTURE, "the a", 10)

    assert len(hits) == 1
    assert nothing == []


async def test_retrieve_records_every_score_and_selects_the_reranked_head(
    db: Sessions,  # noqa: F811
    document: Document,
    embedder: FakeEmbedder,
) -> None:
    reranker = FakeReranker()
    async with db() as session, session.begin():
        result = await retrieve(
            session,
            embedder,
            reranker,
            document_id=document.id,
            question="Which graph database stores the entities?",
            top_k=2,
            reranker_name="fake",
        )

    assert len(result.candidates) == len(TEXTS)  # dense returns every chunk of a tiny doc
    assert [c.fused_rank for c in result.candidates] == list(range(1, len(TEXTS) + 1))
    assert all(c.dense_rank is not None for c in result.candidates)
    neo4j = next(c for c in result.candidates if c.text.startswith("Neo4j"))
    assert neo4j.keyword_rank == 1
    assert neo4j.rerank_rank == 1
    assert result.selected[0].chunk_id == neo4j.chunk_id
    assert len(result.selected) == 2
    assert {"embed_query", "dense", "keyword", "fusion", "rerank"} <= set(result.timings_ms)


async def test_a_failing_reranker_falls_back_to_the_fused_order(
    db: Sessions,  # noqa: F811
    document: Document,
    embedder: FakeEmbedder,
) -> None:
    reranker = FakeReranker(error=ValueError("Could not load model"))
    async with db() as session, session.begin():
        result = await retrieve(
            session,
            embedder,
            reranker,
            document_id=document.id,
            question="Which graph database stores the entities?",
            top_k=2,
            reranker_name="fake",
        )

    assert result.reranker is None
    assert result.reranker_error == "ValueError: Could not load model"
    assert [c.fused_rank for c in result.selected] == [1, 2]
    assert all(c.rerank_score is None for c in result.candidates)


async def ask_and_answer(
    db: Sessions,  # noqa: F811
    redis: Redis,
    embedder: FakeEmbedder,
    chat: FakeChat,
    document: Document,
    question: str,
    reasoning: bool = False,
) -> tuple[Question, list[QuestionEvent]]:
    queue = FakeQueue()
    async with db() as session:
        row = await ask(
            session,
            queue,  # type: ignore[arg-type]
            Settings(environment="test"),
            document.id,
            question,
            reasoning=reasoning,
        )
    assert queue.jobs == [("answer_question", (str(row.id),))]

    deps = AnswerDeps(
        sessions=db,
        redis=redis,
        embedder=embedder,
        reranker=FakeReranker(),
        chat=chat,
        reranker_name="fake",
        top_k=3,
    )
    await answer_question(deps, row.id)
    events = [
        e
        async for e in read_stream(
            redis, question_channel(row.id), QuestionEvent, is_terminal, block_ms=100
        )
    ]
    async with db() as session:
        stored = await session.get(Question, row.id)
        assert stored is not None
        return stored, events


async def test_answer_streams_tokens_and_stores_checked_citations(
    db: Sessions,  # noqa: F811
    redis: Redis,
    document: Document,
    embedder: FakeEmbedder,
) -> None:
    reply = "Neo4j stores the graph [1]. It also keeps communities [1][2]. Not real [9]."
    chat = FakeChat(reply)

    stored, events = await ask_and_answer(
        db, redis, embedder, chat, document, "Which graph database stores the entities?"
    )

    kinds = [e.kind for e in events]
    assert kinds[0] is QuestionEventKind.STATUS
    assert QuestionEventKind.RETRIEVAL in kinds
    assert kinds[-1] is QuestionEventKind.ANSWERED
    assert kinds.index(QuestionEventKind.RETRIEVAL) < kinds.index(QuestionEventKind.TOKEN)
    assert "".join(e.text for e in events if e.kind is QuestionEventKind.TOKEN) == reply

    assert stored.status is QuestionStatus.ANSWERED
    assert stored.answer == reply
    assert [c["n"] for c in stored.citations] == [1, 2]
    assert stored.citations[0]["chunk_id"] == stored.retrieval["selected"][0]
    assert stored.invalid_citations == [9]
    assert stored.usage == {"input_tokens": 123, "output_tokens": 45}
    assert stored.provider == "fake"
    assert {"dense", "keyword", "rerank", "first_token", "generate", "total"} <= set(stored.timings)
    system, [message] = chat.prompts[0]
    assert "only the numbered passages" in system
    assert message.content.startswith("Passages:\n\n[1] (page 2, section: Overview)\nNeo4j")


@pytest.mark.parametrize(
    ("asked", "capable", "requested"),
    [(True, True, True), (True, False, False), (False, True, False)],
)
async def test_the_model_thinks_only_when_asked_and_able(
    db: Sessions,  # noqa: F811
    redis: Redis,
    document: Document,
    embedder: FakeEmbedder,
    asked: bool,
    capable: bool,
    requested: bool,
) -> None:
    chat = FakeChat("<think>Passage [2] looks off.</think>Neo4j [1].")
    chat.can_reason = capable

    stored, _ = await ask_and_answer(
        db, redis, embedder, chat, document, "Which graph database?", reasoning=asked
    )

    assert stored.reasoning is asked
    assert chat.reasoning_requests == [requested]
    assert [c["n"] for c in stored.citations] == [1]


async def test_a_question_with_no_match_is_answered_without_the_model(
    db: Sessions,  # noqa: F811
    redis: Redis,
    embedder: FakeEmbedder,
) -> None:
    async with db() as session:
        empty = Document(filename="empty.pdf", sha256="b" * 64, status=DocumentStatus.READY)
        session.add(empty)
        await session.commit()
    chat = FakeChat("should not be used")

    stored, _ = await ask_and_answer(db, redis, embedder, chat, empty, "Anything?")

    assert stored.answer == NO_CONTEXT_ANSWER
    assert chat.prompts == []


async def test_a_provider_error_fails_the_question_with_its_message(
    db: Sessions,  # noqa: F811
    redis: Redis,
    document: Document,
    embedder: FakeEmbedder,
) -> None:
    chat = FakeChat("Partial", error=ChatError("Claude declined to answer this question."))

    stored, events = await ask_and_answer(db, redis, embedder, chat, document, "Budget?")

    assert stored.status is QuestionStatus.FAILED
    assert stored.error == "Claude declined to answer this question."
    assert stored.answer == "Partial"
    assert events[-1].kind is QuestionEventKind.FAILED


async def test_questions_are_validated(db: Sessions, document: Document) -> None:  # noqa: F811
    settings = Settings(environment="test", max_question_chars=20)
    async with db() as session:
        with pytest.raises(InvalidQuestion, match="empty"):
            await ask(session, FakeQueue(), settings, document.id, "   ")  # type: ignore[arg-type]
        with pytest.raises(InvalidQuestion, match="20 characters"):
            await ask(session, FakeQueue(), settings, document.id, "x" * 21)  # type: ignore[arg-type]


async def test_graphql_question_exposes_candidates_and_citations(
    db: Sessions,  # noqa: F811
    redis: Redis,
    document: Document,
    embedder: FakeEmbedder,
    tmp_path: Path,
) -> None:
    stored, _ = await ask_and_answer(
        db, redis, embedder, FakeChat("Neo4j [1]."), document, "Which graph database?"
    )
    settings = Settings(environment="test", storage_dir=str(tmp_path))
    app = create_app(settings, use_lifespan=False)
    app.state.resources = AppResources(
        settings=settings,
        redis=redis,
        queue=FakeQueue(),  # type: ignore[arg-type]
        health_checks={},
        sessions=db,
    )
    query = """
      query ($id: ID!, $doc: ID!) {
        question(id: $id) {
          status answer citations { n chunkId } invalidCitations reranker
          candidates { chunkId fusedRank denseRank keywordRank rerankScore selected passageNumber }
          timings { step ms } usage { inputTokens outputTokens }
        }
        document(id: $doc) { questions { id text } }
      }
    """
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/graphql",
            json={"query": query, "variables": {"id": str(stored.id), "doc": str(document.id)}},
        )
    body: dict[str, Any] = response.json()
    assert "errors" not in body, body
    question = body["data"]["question"]
    assert question["status"] == "ANSWERED"
    assert question["citations"][0]["n"] == 1
    first = next(c for c in question["candidates"] if c["passageNumber"] == 1)
    assert first["chunkId"] == question["citations"][0]["chunkId"]
    assert sum(c["selected"] for c in question["candidates"]) == 3
    assert question["timings"][-1]["step"] == "total"
    assert body["data"]["document"]["questions"][0]["id"] == str(stored.id)
