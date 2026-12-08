"""Answer one question: retrieve, rerank, generate with citations, record everything.

Each step publishes events to the question's Redis Stream, so the browser shows the
candidates as soon as retrieval ends and the answer token by token. The final state
(answer, citations, every candidate's scores, timings, usage) is stored on the question
row, which is what a later visit replays.
"""

import contextlib
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import AnswerMode, ChunkStrategy, Question, QuestionStatus
from app.generation.events import QuestionEvent, QuestionEventKind, question_channel
from app.generation.prompt import (
    GRAPH_SYSTEM_PROMPT,
    NO_CONTEXT_ANSWER,
    SYSTEM_PROMPT,
    build_messages,
    check_citations,
)
from app.graph.search import GraphRetrieval, global_search, local_search
from app.pipeline.publisher import append
from app.providers.base import ChatError, ChatModel, Embedder, Reranker, Usage
from app.retrieval.search import Candidate, retrieve

# Tokens are batched into one event per interval: a model streaming 100 tokens/s would
# otherwise mean 100 stream entries and websocket frames per second.
TOKEN_FLUSH_SECONDS = 0.05


@dataclass
class AnswerDeps:
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    embedder: Embedder
    reranker: Reranker | None
    chat: ChatModel
    reranker_name: str | None = None
    candidates_per_retriever: int = 30
    rerank_top: int = 20
    top_k: int = 6
    max_tokens: int = 4096
    graph: AsyncDriver | None = None
    local_entities: int = 10
    local_relations: int = 30
    global_communities: int = 8
    concurrency: int = 4


async def _update(
    sessions: async_sessionmaker[AsyncSession], qid: uuid.UUID, **values: Any
) -> None:
    async with sessions() as session:
        question = await session.get(Question, qid)
        assert question is not None
        for key, value in values.items():
            setattr(question, key, value)
        await session.commit()


async def _vector_retrieval(
    deps: AnswerDeps,
    document_id: uuid.UUID,
    text: str,
    strategy: ChunkStrategy,
    timings: dict[str, float],
) -> tuple[list[Candidate], str, dict[str, Any]]:
    async with deps.sessions() as session, session.begin():
        result = await retrieve(
            session,
            deps.embedder,
            deps.reranker,
            document_id=document_id,
            question=text,
            strategy=strategy,
            candidates_per_retriever=deps.candidates_per_retriever,
            rerank_top=deps.rerank_top,
            top_k=deps.top_k,
            reranker_name=deps.reranker_name,
        )
    timings.update(result.timings_ms)
    passages = result.selected
    retrieval: dict[str, Any] = {
        "mode": AnswerMode.VECTOR.value,
        "candidates": [c.as_dict() for c in result.candidates],
        "selected": [str(c.chunk_id) for c in passages],
        "reranker": result.reranker,
        "reranker_error": result.reranker_error,
        "params": {
            "strategy": strategy.value,
            "candidates_per_retriever": deps.candidates_per_retriever,
            "rerank_top": deps.rerank_top,
            "top_k": deps.top_k,
            "rrf_k": 60,
        },
    }
    return passages, "", retrieval


async def _graph_retrieval(
    deps: AnswerDeps,
    mode: AnswerMode,
    document_id: uuid.UUID,
    text: str,
    timings: dict[str, float],
) -> tuple[list[Candidate], str, dict[str, Any], Usage]:
    if deps.graph is None:
        raise LookupError("Graph answers need Neo4j, which is not configured.")
    result: GraphRetrieval
    async with deps.sessions() as session:
        if mode is AnswerMode.GRAPH_LOCAL:
            result = await local_search(
                session,
                deps.graph,
                deps.embedder,
                document_id=document_id,
                question=text,
                entities_k=deps.local_entities,
                relations_k=deps.local_relations,
                top_k=deps.top_k,
            )
            params: dict[str, Any] = {
                "entities": deps.local_entities,
                "relations": deps.local_relations,
                "top_k": deps.top_k,
            }
        else:
            result = await global_search(
                session,
                deps.graph,
                deps.chat,
                document_id=document_id,
                question=text,
                max_communities=deps.global_communities,
                top_k=deps.top_k,
                concurrency=deps.concurrency,
            )
            params = {"communities": deps.global_communities, "top_k": deps.top_k}
    timings.update(result.timings_ms)
    retrieval: dict[str, Any] = {
        "mode": mode.value,
        "candidates": [c.as_dict() for c in result.passages],
        "selected": [str(c.chunk_id) for c in result.passages],
        "reranker": None,
        "reranker_error": None,
        "graph": result.path(),
        "notes": result.notes,
        "params": params,
    }
    return result.passages, result.notes, retrieval, result.usage


async def answer_question(deps: AnswerDeps, question_id: uuid.UUID) -> bool:
    channel = question_channel(question_id)

    async def emit(kind: QuestionEventKind, message: str = "", text: str = "", **data: Any) -> None:
        event = QuestionEvent(
            question_id=question_id, kind=kind, message=message, text=text, data=data
        )
        await append(deps.redis, channel, event)

    timings: dict[str, float] = {}
    answer = ""
    total_start = time.perf_counter()
    try:
        async with deps.sessions() as session:
            question = await session.get(Question, question_id)
            if question is None:
                raise LookupError(f"question {question_id} not found")
            text, document_id, strategy = question.text, question.document_id, question.strategy
            mode = question.mode
        map_usage = Usage(0, 0)

        await _update(deps.sessions, question_id, status=QuestionStatus.RETRIEVING)
        if mode is AnswerMode.VECTOR:
            await emit(QuestionEventKind.STATUS, "Searching the document", step="retrieving")
            passages, notes, retrieval = await _vector_retrieval(
                deps, document_id, text, strategy, timings
            )
        else:
            step = (
                "Walking the knowledge graph"
                if mode is AnswerMode.GRAPH_LOCAL
                else "Reading the community reports"
            )
            await emit(QuestionEventKind.STATUS, step, step="retrieving")
            passages, notes, retrieval, map_usage = await _graph_retrieval(
                deps, mode, document_id, text, timings
            )
        await _update(
            deps.sessions,
            question_id,
            status=QuestionStatus.GENERATING,
            retrieval=retrieval,
            provider=deps.chat.provider,
            model=deps.chat.model,
        )
        await emit(QuestionEventKind.RETRIEVAL, timings=dict(timings), **retrieval)

        usage = Usage(0, 0)
        if passages:
            await emit(
                QuestionEventKind.STATUS,
                f"Writing the answer with {deps.chat.model}",
                step="generating",
            )
            start = time.perf_counter()
            first_token: float | None = None
            buffer, last_flush = "", time.perf_counter()
            async for piece in deps.chat.stream(
                GRAPH_SYSTEM_PROMPT if notes else SYSTEM_PROMPT,
                build_messages(text, passages, notes),
                max_tokens=deps.max_tokens,
            ):
                if isinstance(piece, Usage):
                    usage = piece
                    continue
                if first_token is None:
                    first_token = time.perf_counter()
                    timings["first_token"] = round((first_token - start) * 1000, 2)
                answer += piece
                buffer += piece
                if time.perf_counter() - last_flush >= TOKEN_FLUSH_SECONDS:
                    await emit(QuestionEventKind.TOKEN, text=buffer)
                    buffer, last_flush = "", time.perf_counter()
            if buffer:
                await emit(QuestionEventKind.TOKEN, text=buffer)
            timings["generate"] = round((time.perf_counter() - start) * 1000, 2)
        else:
            answer = NO_CONTEXT_ANSWER
            await emit(QuestionEventKind.TOKEN, text=answer)

        check = check_citations(answer, len(passages))
        citations = [{"n": n, "chunk_id": str(passages[n - 1].chunk_id)} for n in check.cited]
        timings["total"] = round((time.perf_counter() - total_start) * 1000, 2)
        usage_dict = {
            "input_tokens": usage.input_tokens + map_usage.input_tokens,
            "output_tokens": usage.output_tokens + map_usage.output_tokens,
        }
        await _update(
            deps.sessions,
            question_id,
            status=QuestionStatus.ANSWERED,
            answer=answer,
            citations=citations,
            invalid_citations=check.invalid,
            timings=timings,
            usage=usage_dict,
            finished_at=datetime.now(UTC),
        )
        await emit(
            QuestionEventKind.ANSWERED,
            answer=answer,
            citations=citations,
            invalid_citations=check.invalid,
            timings=timings,
            usage=usage_dict,
        )
        return True
    except Exception as exc:
        message = str(exc) if isinstance(exc, ChatError | LookupError) else f"Answer failed: {exc}"
        timings["total"] = round((time.perf_counter() - total_start) * 1000, 2)
        with contextlib.suppress(Exception):  # still tell the browser
            await _update(
                deps.sessions,
                question_id,
                status=QuestionStatus.FAILED,
                answer=answer,
                error=message,
                timings=timings,
                finished_at=datetime.now(UTC),
            )
        await emit(QuestionEventKind.FAILED, message)
        return False
