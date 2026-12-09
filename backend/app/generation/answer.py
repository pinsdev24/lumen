"""Answer one question: retrieve, rerank, generate with citations, record everything.

Each step publishes events to the question's Redis Stream, so the browser shows the
candidates as soon as retrieval ends and the answer token by token. The final state
(answer, citations, every candidate's scores, timings, usage) is stored on the question
row, which is what a later visit replays.
"""

import asyncio
import contextlib
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from neo4j import AsyncDriver
from opentelemetry.trace import Span
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import AnswerMode, ChunkStrategy, Document, GraphStatus, Question, QuestionStatus
from app.generation.events import QuestionEvent, QuestionEventKind, question_channel
from app.generation.prompt import (
    GRAPH_SYSTEM_PROMPT,
    NO_CONTEXT_ANSWER,
    SYSTEM_PROMPT,
    build_messages,
    check_citations,
)
from app.graph import store
from app.graph.search import GraphRetrieval, global_search, local_search
from app.observability import record_failure, set_attributes, tracer
from app.pipeline.publisher import append
from app.providers.base import ChatError, ChatModel, Embedder, Reranker, Usage
from app.retrieval.fusion import DEFAULT_K, reciprocal_rank_fusion
from app.retrieval.search import Candidate, RetrievalResult, retrieve
from app.router.router import Route, route

MODE_LABELS = {
    AnswerMode.AUTO: "Auto",
    AnswerMode.VECTOR: "Vector",
    AnswerMode.GRAPH_LOCAL: "Graph: local",
    AnswerMode.GRAPH_GLOBAL: "Graph: global",
    AnswerMode.FUSED: "Fused",
}

# Tokens are batched into one event per interval: a model streaming 100 tokens/s would
# otherwise mean 100 stream entries and websocket frames per second.
TOKEN_FLUSH_SECONDS = 0.05


@dataclass
class AnswerDeps:
    """What answering needs: stores, providers and the retrieval settings."""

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
    router_method: str = "model"


async def _update(
    sessions: async_sessionmaker[AsyncSession], qid: uuid.UUID, **values: Any
) -> None:
    async with sessions() as session:
        question = await session.get(Question, qid)
        assert question is not None
        for key, value in values.items():
            setattr(question, key, value)
        await session.commit()


async def _hybrid(
    deps: AnswerDeps, document_id: uuid.UUID, text: str, strategy: ChunkStrategy
) -> RetrievalResult:
    async with deps.sessions() as session, session.begin():
        return await retrieve(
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


async def _vector_retrieval(
    deps: AnswerDeps,
    document_id: uuid.UUID,
    text: str,
    strategy: ChunkStrategy,
    timings: dict[str, float],
) -> tuple[list[Candidate], str, dict[str, Any]]:
    with tracer.start_as_current_span("retrieve.vector") as span:
        result = await _hybrid(deps, document_id, text, strategy)
        set_attributes(span, "lumen.timing_ms", result.timings_ms)
        span.set_attribute("lumen.candidates", len(result.candidates))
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
    with tracer.start_as_current_span(f"retrieve.{mode.value}") as span:
        own: dict[str, float] = {}
        found = await _graph_search(deps, mode, document_id, text, own)
        set_attributes(span, "lumen.timing_ms", own)
        span.set_attribute("lumen.passages", len(found[0]))
        span.set_attribute("lumen.map_input_tokens", found[3].input_tokens)
    timings.update(own)
    return found


async def _graph_search(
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


async def _fused_retrieval(
    deps: AnswerDeps,
    document_id: uuid.UUID,
    text: str,
    strategy: ChunkStrategy,
    timings: dict[str, float],
) -> tuple[list[Candidate], str, dict[str, Any], Usage]:
    """Vector and graph local retrieval side by side, their passages fused with RRF.
    Each keeps its own ranking; a passage both found rises to the top."""
    vector_timings: dict[str, float] = {}
    graph_timings: dict[str, float] = {}
    start = time.perf_counter()
    (vector, _, vector_trace), (graph, notes, graph_trace, usage) = await asyncio.gather(
        _vector_retrieval(deps, document_id, text, strategy, vector_timings),
        _graph_retrieval(deps, AnswerMode.GRAPH_LOCAL, document_id, text, graph_timings),
    )
    fuse_start = time.perf_counter()
    timings.update(vector_timings)
    for step, ms in graph_timings.items():
        timings[f"graph_{step}" if step in timings else step] = ms
    by_id: dict[uuid.UUID, Candidate] = {}
    for rank, candidate in enumerate(vector, start=1):
        candidate.vector_rank = rank
        by_id[candidate.chunk_id] = candidate
    for rank, candidate in enumerate(graph, start=1):
        existing = by_id.setdefault(candidate.chunk_id, candidate)
        existing.graph_rank = rank
    scores = reciprocal_rank_fusion(
        [[c.chunk_id for c in vector], [c.chunk_id for c in graph]], k=DEFAULT_K
    )
    fused: list[Candidate] = []
    for rank, (chunk_id, score) in enumerate(scores.items(), start=1):
        candidate = by_id[chunk_id]
        candidate.fused_rank, candidate.fused_score = rank, round(score, 6)
        candidate.rerank_rank = candidate.rerank_score = None
        candidate.selected = rank <= deps.top_k
        fused.append(candidate)
    passages = [c for c in fused if c.selected]
    timings["fuse"] = round((time.perf_counter() - fuse_start) * 1000, 2)
    timings["retrieve_parallel"] = round((time.perf_counter() - start) * 1000, 2)
    retrieval: dict[str, Any] = {
        "mode": AnswerMode.FUSED.value,
        "candidates": [c.as_dict() for c in fused],
        "selected": [str(c.chunk_id) for c in passages],
        "reranker": vector_trace.get("reranker"),
        "reranker_error": vector_trace.get("reranker_error"),
        "graph": graph_trace.get("graph"),
        "notes": notes,
        "params": {
            "vector": vector_trace["params"],
            "graph": graph_trace["params"],
            "rrf_k": DEFAULT_K,
            "top_k": deps.top_k,
        },
    }
    return passages, notes, retrieval, usage


RETRIEVAL_STEPS = {
    AnswerMode.VECTOR: "Searching the document",
    AnswerMode.GRAPH_LOCAL: "Walking the knowledge graph",
    AnswerMode.GRAPH_GLOBAL: "Reading the community reports",
    AnswerMode.FUSED: "Searching the document and the knowledge graph",
}


async def retrieve_for_mode(
    deps: AnswerDeps,
    mode: AnswerMode,
    document_id: uuid.UUID,
    text: str,
    strategy: ChunkStrategy,
    timings: dict[str, float],
) -> tuple[list[Candidate], str, dict[str, Any], Usage]:
    """The passages, graph notes and retrieval trace for one question in one (resolved)
    mode, plus any model usage retrieval itself spent (global search's map step). The
    eval runner calls this too, so evals measure exactly what answers use."""
    if mode is AnswerMode.FUSED:
        return await _fused_retrieval(deps, document_id, text, strategy, timings)
    if mode is AnswerMode.VECTOR:
        passages, notes, retrieval = await _vector_retrieval(
            deps, document_id, text, strategy, timings
        )
        return passages, notes, retrieval, Usage(0, 0)
    if mode in (AnswerMode.GRAPH_LOCAL, AnswerMode.GRAPH_GLOBAL):
        return await _graph_retrieval(deps, mode, document_id, text, timings)
    raise ValueError(f"{mode} must be resolved by the router before retrieval")


async def choose_route(deps: AnswerDeps, question: Question, document: Document) -> Route:
    """Run the router for a question. In auto mode the router also gets the names and
    aliases of the document's graph entities, so it can tell when a question names them."""
    graph_ready = document.graph_status is GraphStatus.READY and deps.graph is not None
    names: list[str] = []
    if question.mode is AnswerMode.AUTO and graph_ready and deps.graph is not None:
        for entity in await store.document_entities(deps.graph, document.id):
            names.append(entity.name)
            names.extend(entity.aliases)
    return await route(
        question.text,
        requested=question.mode,
        graph_ready=graph_ready,
        entity_names=names,
        chat=deps.chat,
        method="rules" if deps.router_method == "rules" else "model",
    )


async def answer_question(deps: AnswerDeps, question_id: uuid.UUID) -> bool:
    """Answer one question (the worker's job), as one trace when tracing is on."""
    with tracer.start_as_current_span(
        "answer_question", attributes={"lumen.question.id": str(question_id)}
    ) as span:
        ok = await _answer_question(deps, question_id, span)
        span.set_attribute("lumen.answered", ok)
        return ok


async def _answer_question(deps: AnswerDeps, question_id: uuid.UUID, span: Span) -> bool:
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
            reasoning = question.reasoning
            routed = bool(question.route)
            if not routed:
                document = await session.get(Document, document_id)
                assert document is not None
                if mode is AnswerMode.AUTO:
                    await emit(QuestionEventKind.STATUS, "Choosing a strategy", step="routing")
                with tracer.start_as_current_span("route") as route_span:
                    decision = await choose_route(deps, question, document)
                    set_attributes(route_span, "lumen.route", decision.as_dict())
        map_usage = Usage(0, 0)

        if not routed:
            mode = decision.mode
            timings["route"] = decision.ms
            span.set_attribute("lumen.mode.requested", decision.requested)
            span.set_attribute("lumen.route.question_type", decision.question_type or "")
            span.set_attribute("lumen.route.method", decision.method)
            await _update(deps.sessions, question_id, mode=mode, route=decision.as_dict())
            await emit(
                QuestionEventKind.ROUTED,
                f"{MODE_LABELS[mode]}: {decision.reason}",
                **decision.as_dict(),
            )

        await _update(deps.sessions, question_id, status=QuestionStatus.RETRIEVING)
        await emit(QuestionEventKind.STATUS, RETRIEVAL_STEPS[mode], step="retrieving")
        span.set_attribute("lumen.mode", mode.value)
        with tracer.start_as_current_span("retrieve", attributes={"lumen.mode": mode.value}):
            passages, notes, retrieval, map_usage = await retrieve_for_mode(
                deps, mode, document_id, text, strategy, timings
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
            with tracer.start_as_current_span(
                "generate",
                attributes={
                    "gen_ai.system": deps.chat.provider,
                    "gen_ai.request.model": deps.chat.model,
                    "lumen.passages": len(passages),
                },
            ) as gen_span:
                start = time.perf_counter()
                first_token: float | None = None
                buffer, last_flush = "", time.perf_counter()
                async for piece in deps.chat.stream(
                    GRAPH_SYSTEM_PROMPT if notes else SYSTEM_PROMPT,
                    build_messages(text, passages, notes),
                    max_tokens=deps.max_tokens,
                    # Asking a model that cannot think would be refused by Ollama.
                    reasoning=reasoning and await deps.chat.supports_reasoning(),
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
                gen_span.set_attribute("gen_ai.usage.input_tokens", usage.input_tokens)
                gen_span.set_attribute("gen_ai.usage.output_tokens", usage.output_tokens)
                if "first_token" in timings:
                    gen_span.set_attribute("lumen.first_token_ms", timings["first_token"])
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
        set_attributes(span, "lumen.timing_ms", timings)
        span.set_attribute("lumen.citations", len(citations))
        span.set_attribute("lumen.invalid_citations", len(check.invalid))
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
        record_failure(span, exc)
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
