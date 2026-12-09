"""GraphQL types and resolvers for questions, answers and their retrieval trace."""

import uuid
from datetime import datetime
from typing import Any

import strawberry
from sqlalchemy import select
from strawberry.scalars import JSON
from strawberry.types import Info

from app.api.graphql.context import Context
from app.api.graphql.documents import sessions
from app.api.graphql.types import ChunkStrategyEnum
from app.db.models import AnswerMode, Question, QuestionStatus
from app.generation.events import QuestionEvent, QuestionEventKind

QuestionStatusEnum = strawberry.enum(QuestionStatus, name="QuestionStatus")
AnswerModeEnum = strawberry.enum(AnswerMode, name="AnswerMode")
QuestionEventKindEnum = strawberry.enum(QuestionEventKind, name="QuestionEventKind")

TIMING_ORDER = [
    "route",
    "embed_query",
    "dense",
    "keyword",
    "fusion",
    "rerank",
    "entity_search",
    "graph_walk",
    "load_communities",
    "map",
    "load_chunks",
    "graph_embed_query",
    "fuse",
    "first_token",
    "generate",
]


@strawberry.type
class PathEntity:
    id: strawberry.ID
    name: str
    type: str
    description: str
    score: float | None = strawberry.field(description="Similarity to the question (seeds).")
    seed: bool = strawberry.field(description="Found by the question; else a neighbour.")


@strawberry.type
class PathRelation:
    id: strawberry.ID
    source_id: strawberry.ID
    target_id: strawberry.ID
    description: str
    weight: float


@strawberry.type
class PathCommunity:
    id: strawberry.ID
    title: str
    level: int
    summary: str
    relevance: float
    points: list[str] = strawberry.field(description="Map-step points (global search).")


@strawberry.type(description="The part of the knowledge graph a graph answer used.")
class AnswerPath:
    entities: list[PathEntity]
    relations: list[PathRelation]
    communities: list[PathCommunity]
    notes: str

    @classmethod
    def from_retrieval(cls, retrieval: dict[str, Any]) -> "AnswerPath | None":
        graph = retrieval.get("graph")
        if not graph:
            return None
        return cls(
            entities=[
                PathEntity(
                    id=strawberry.ID(e["id"]),
                    name=e["name"],
                    type=e["type"],
                    description=e.get("description", ""),
                    score=e.get("score"),
                    seed=bool(e.get("seed")),
                )
                for e in graph.get("entities", [])
            ],
            relations=[
                PathRelation(
                    id=strawberry.ID(r["id"]),
                    source_id=strawberry.ID(r["source_id"]),
                    target_id=strawberry.ID(r["target_id"]),
                    description=r.get("description", ""),
                    weight=float(r.get("weight", 0)),
                )
                for r in graph.get("relations", [])
            ],
            communities=[
                PathCommunity(
                    id=strawberry.ID(c["id"]),
                    title=c.get("title", ""),
                    level=int(c.get("level", 0)),
                    summary=c.get("summary", ""),
                    relevance=float(c.get("relevance", 0)),
                    points=list(c.get("points", [])),
                )
                for c in graph.get("communities", [])
            ],
            notes=str(retrieval.get("notes", "")),
        )


@strawberry.type(description="Wording and graph signals the router's rules found.")
class RouteSignals:
    theme_terms: list[str]
    multi_hop_terms: list[str]
    fact_terms: list[str]
    entities: list[str] = strawberry.field(description="Graph entities the question names.")


@strawberry.type(description="How the strategy for a question was chosen.")
class Route:
    requested: AnswerModeEnum  # type: ignore[valid-type]
    mode: AnswerModeEnum  # type: ignore[valid-type]
    question_type: str | None = strawberry.field(
        description="fact, multi_hop, theme or mixed; null when the reader chose the mode."
    )
    method: str = strawberry.field(description="model, rules, or user (reader's choice).")
    reason: str
    signals: RouteSignals
    error: str | None = strawberry.field(description="Why the router model was not used.")
    downgraded: bool = strawberry.field(
        description="A graph mode was chosen but the graph was not ready."
    )
    ms: float

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Route | None":
        if not data:
            return None
        signals = data.get("signals") or {}
        return cls(
            requested=AnswerMode(data["requested"]),
            mode=AnswerMode(data["mode"]),
            question_type=data.get("question_type"),
            method=str(data.get("method", "")),
            reason=str(data.get("reason", "")),
            signals=RouteSignals(
                theme_terms=list(signals.get("theme_terms", [])),
                multi_hop_terms=list(signals.get("multi_hop_terms", [])),
                fact_terms=list(signals.get("fact_terms", [])),
                entities=list(signals.get("entities", [])),
            ),
            error=data.get("error"),
            downgraded=bool(data.get("downgraded")),
            ms=float(data.get("ms", 0)),
        )


@strawberry.type(description="One chunk the retrievers returned, with its score at each step.")
class RetrievalCandidate:
    chunk_id: strawberry.ID
    ordinal: int
    text: str
    heading_path: list[str]
    page_start: int
    page_end: int
    bboxes: JSON
    dense_rank: int | None
    dense_score: float | None
    keyword_rank: int | None
    keyword_score: float | None
    fused_rank: int
    fused_score: float
    rerank_rank: int | None
    rerank_score: float | None
    selected: bool
    vector_rank: int | None = strawberry.field(
        description="Fused answers: rank among vector passages."
    )
    graph_rank: int | None = strawberry.field(
        description="Fused answers: rank among graph passages."
    )
    passage_number: int | None = strawberry.field(
        description="The [n] the answer uses for this chunk, when it was given to the model."
    )

    @classmethod
    def from_dict(cls, data: dict[str, Any], passage_number: int | None) -> "RetrievalCandidate":
        return cls(
            chunk_id=strawberry.ID(data["chunk_id"]),
            ordinal=data["ordinal"],
            text=data["text"],
            heading_path=list(data.get("heading_path") or []),
            page_start=data["page_start"],
            page_end=data["page_end"],
            bboxes=JSON(data.get("bboxes") or []),
            dense_rank=data.get("dense_rank"),
            dense_score=data.get("dense_score"),
            keyword_rank=data.get("keyword_rank"),
            keyword_score=data.get("keyword_score"),
            fused_rank=data["fused_rank"],
            fused_score=data["fused_score"],
            rerank_rank=data.get("rerank_rank"),
            rerank_score=data.get("rerank_score"),
            selected=bool(data.get("selected")),
            vector_rank=data.get("vector_rank"),
            graph_rank=data.get("graph_rank"),
            passage_number=passage_number,
        )


@strawberry.type
class Citation:
    n: int
    chunk_id: strawberry.ID


@strawberry.type
class Timing:
    step: str
    ms: float


@strawberry.type(name="TokenUsage")
class TokenUsage:
    input_tokens: int
    output_tokens: int


@strawberry.type(name="Question")
class QuestionType:
    id: strawberry.ID
    document_id: strawberry.ID
    text: str
    strategy: ChunkStrategyEnum  # type: ignore[valid-type]
    mode: AnswerModeEnum = strawberry.field(  # type: ignore[valid-type]
        description="The mode used; AUTO until the router has chosen."
    )
    route: Route | None
    reasoning: bool = strawberry.field(
        description="Whether the reader asked the model to think before answering."
    )
    comparison_id: strawberry.ID | None = strawberry.field(
        description="Shared by the questions of one comparison."
    )
    status: QuestionStatusEnum  # type: ignore[valid-type]
    answer: str
    answer_path: AnswerPath | None
    citations: list[Citation]
    invalid_citations: list[int] = strawberry.field(
        description="Numbers the model cited that match no passage."
    )
    candidates: list[RetrievalCandidate] = strawberry.field(
        description="Every fused candidate, in fused order."
    )
    reranker: str | None
    reranker_error: str | None = strawberry.field(
        description="Why reranking was skipped, when the reranker failed."
    )
    retrieval_params: JSON
    timings: list[Timing]
    usage: TokenUsage | None
    provider: str | None
    model: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None

    @classmethod
    def from_model(cls, q: Question) -> "QuestionType":
        retrieval = q.retrieval or {}
        selected = list(retrieval.get("selected") or [])
        numbers = {cid: i for i, cid in enumerate(selected, start=1)}
        timings = q.timings or {}
        steps = [s for s in TIMING_ORDER if s in timings] + (
            ["total"] if "total" in timings else []
        )
        return cls(
            id=strawberry.ID(str(q.id)),
            document_id=strawberry.ID(str(q.document_id)),
            text=q.text,
            strategy=q.strategy,
            mode=q.mode,
            route=Route.from_dict(q.route or {}),
            reasoning=q.reasoning,
            comparison_id=strawberry.ID(str(q.comparison_id)) if q.comparison_id else None,
            status=q.status,
            answer=q.answer,
            answer_path=AnswerPath.from_retrieval(retrieval),
            citations=[
                Citation(n=c["n"], chunk_id=strawberry.ID(c["chunk_id"])) for c in q.citations or []
            ],
            invalid_citations=list(q.invalid_citations or []),
            candidates=[
                RetrievalCandidate.from_dict(c, numbers.get(c["chunk_id"]))
                for c in retrieval.get("candidates") or []
            ],
            reranker=retrieval.get("reranker"),
            reranker_error=retrieval.get("reranker_error"),
            retrieval_params=JSON(retrieval.get("params") or {}),
            timings=[Timing(step=s, ms=float(timings[s])) for s in steps],
            usage=TokenUsage(**q.usage) if q.usage else None,
            provider=q.provider,
            model=q.model,
            error=q.error,
            created_at=q.created_at,
            finished_at=q.finished_at,
        )


async def load_question(info: Info[Context, None], question_id: uuid.UUID) -> QuestionType | None:
    async with sessions(info) as session:
        question = await session.get(Question, question_id)
        return QuestionType.from_model(question) if question else None


@strawberry.type(name="QuestionEvent")
class QuestionEventType:
    question_id: strawberry.ID
    kind: QuestionEventKindEnum  # type: ignore[valid-type]
    message: str
    text: str = strawberry.field(description="A piece of the answer, on TOKEN events.")
    at: datetime

    @strawberry.field(
        description="The question as stored when this event was sent. Resolved on RETRIEVAL, "
        "ANSWERED and FAILED events only (null otherwise), so the browser receives typed "
        "candidates and citations without a second request."
    )
    async def question(self, info: Info[Context, None]) -> QuestionType | None:
        if self.kind is QuestionEventKind.STATUS or self.kind is QuestionEventKind.TOKEN:
            return None
        return await load_question(info, uuid.UUID(self.question_id))

    @classmethod
    def from_domain(cls, event: QuestionEvent) -> "QuestionEventType":
        return cls(
            question_id=strawberry.ID(str(event.question_id)),
            kind=event.kind,
            message=event.message,
            text=event.text,
            at=event.at,
        )


async def resolve_question(info: Info[Context, None], id: strawberry.ID) -> QuestionType | None:
    return await load_question(info, uuid.UUID(str(id)))


async def resolve_document_questions(
    info: Info[Context, None], document_id: uuid.UUID, limit: int
) -> list[QuestionType]:
    async with sessions(info) as session:
        rows = await session.scalars(
            select(Question)
            .where(Question.document_id == document_id)
            .order_by(Question.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
        return [QuestionType.from_model(q) for q in rows]


@strawberry.type(name="Comparison", description="One question answered in several modes.")
class ComparisonType:
    id: strawberry.ID
    questions: list[QuestionType]


async def resolve_comparison(info: Info[Context, None], id: strawberry.ID) -> ComparisonType | None:
    async with sessions(info) as session:
        rows = list(
            await session.scalars(
                select(Question)
                .where(Question.comparison_id == uuid.UUID(str(id)))
                .order_by(Question.created_at, Question.id)
            )
        )
    if not rows:
        return None
    order = {mode: i for i, mode in enumerate(AnswerMode)}
    rows.sort(key=lambda q: order[AnswerMode((q.route or {}).get("requested", q.mode))])
    return ComparisonType(id=id, questions=[QuestionType.from_model(q) for q in rows])
