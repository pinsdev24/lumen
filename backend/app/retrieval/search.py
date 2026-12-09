"""Hybrid retrieval over one document's chunks.

Two retrievers run side by side and see the same question:

- dense: cosine similarity between the question embedding and every chunk embedding
  (pgvector HNSW index), good at paraphrase and meaning;
- keyword: Postgres full-text search with ts_rank_cd over the generated tsvector
  column, good at exact names, numbers and rare terms the embedding blurs.

Their rankings are merged with Reciprocal Rank Fusion, then a cross-encoder reranks the
fused head. Every candidate keeps the score and rank it had at each step, so the UI can
show why a passage was (or was not) used.
"""

import logging
import time
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chunk, ChunkStrategy
from app.providers.base import Embedder, Reranker
from app.retrieval.fusion import reciprocal_rank_fusion

logger = logging.getLogger(__name__)

# OR the question's lexemes instead of AND-ing them (plainto_tsquery's default): a
# natural-language question rarely has every word in one passage, and ts_rank_cd
# already rewards passages that match more of them.
_KEYWORD_SQL = text(
    """
    WITH q AS (
        SELECT to_tsquery(
            'english',
            replace(plainto_tsquery('english', :query)::text, ' & ', ' | ')
        ) AS query
    )
    SELECT c.id, ts_rank_cd(c.tsv, q.query) AS score
    FROM chunks c, q
    WHERE c.document_id = :document_id
      AND c.strategy = CAST(:strategy AS chunk_strategy)
      AND q.query::text <> ''
      AND c.tsv @@ q.query
    ORDER BY score DESC, c.ordinal
    LIMIT :limit
    """
)


@dataclass(slots=True)
class Candidate:
    """A chunk considered for an answer, with its score and rank at every step.

    The retrieval inspector draws these fields, so a passage that was not used still
    shows where it ranked and why it fell out."""

    chunk_id: uuid.UUID
    ordinal: int
    text: str
    heading_path: list[str]
    page_start: int
    page_end: int
    bboxes: list[dict[str, Any]]
    dense_rank: int | None = None
    dense_score: float | None = None
    keyword_rank: int | None = None
    keyword_score: float | None = None
    fused_rank: int = 0
    fused_score: float = 0.0
    rerank_rank: int | None = None
    rerank_score: float | None = None
    selected: bool = False
    # Fused answers: the passage's rank in the vector and graph lists that were fused.
    vector_rank: int | None = None
    graph_rank: int | None = None

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["chunk_id"] = str(self.chunk_id)
        return data


@dataclass(slots=True)
class RetrievalResult:
    """Every candidate, the step timings, and which reranker ran (or why none did)."""

    candidates: list[Candidate]
    timings_ms: dict[str, float] = field(default_factory=dict)
    reranker: str | None = None
    reranker_error: str | None = None

    @property
    def selected(self) -> list[Candidate]:
        """The candidates that became numbered passages, in final order."""
        chosen = [c for c in self.candidates if c.selected]
        return sorted(chosen, key=lambda c: c.rerank_rank or c.fused_rank)


async def dense_search(
    session: AsyncSession,
    document_id: uuid.UUID,
    strategy: ChunkStrategy,
    vector: Sequence[float],
    limit: int,
) -> list[tuple[uuid.UUID, float]]:
    # The document filter runs after the HNSW scan; an iterative scan keeps reading the
    # index until `limit` rows pass the filter (pgvector >= 0.8). Order is re-applied
    # below because relaxed_order may return near-ties slightly out of order.
    """Nearest chunks to the question vector by cosine similarity, best first."""
    await session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    distance = Chunk.embedding.cosine_distance(list(vector))
    rows = await session.execute(
        select(Chunk.id, distance.label("distance"))
        .where(
            Chunk.document_id == document_id,
            Chunk.strategy == strategy,
            Chunk.embedding.is_not(None),
        )
        .order_by(distance)
        .limit(limit)
    )
    hits = [(row.id, 1.0 - float(row.distance)) for row in rows]
    return sorted(hits, key=lambda hit: hit[1], reverse=True)


async def keyword_search(
    session: AsyncSession,
    document_id: uuid.UUID,
    strategy: ChunkStrategy,
    query: str,
    limit: int,
) -> list[tuple[uuid.UUID, float]]:
    """Chunks matching the question's words by full-text search, best first."""
    rows = await session.execute(
        _KEYWORD_SQL,
        {
            "query": query,
            "document_id": document_id,
            "strategy": strategy.value,
            "limit": limit,
        },
    )
    return [(row.id, float(row.score)) for row in rows]


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


async def retrieve(
    session: AsyncSession,
    embedder: Embedder,
    reranker: Reranker | None,
    *,
    document_id: uuid.UUID,
    question: str,
    strategy: ChunkStrategy = ChunkStrategy.STRUCTURE,
    candidates_per_retriever: int = 30,
    rerank_top: int = 20,
    top_k: int = 6,
    reranker_name: str | None = None,
) -> RetrievalResult:
    """Hybrid retrieval for one question.

    Dense and keyword search each return `candidates_per_retriever` chunks; RRF merges
    them; the cross-encoder reorders the first `rerank_top`; the best `top_k` are
    marked selected and become the answer's numbered passages."""
    timings: dict[str, float] = {}

    start = time.perf_counter()
    [vector] = await embedder.embed([question])
    timings["embed_query"] = _ms(start)

    start = time.perf_counter()
    dense = await dense_search(session, document_id, strategy, vector, candidates_per_retriever)
    timings["dense"] = _ms(start)

    start = time.perf_counter()
    keyword = await keyword_search(
        session, document_id, strategy, question, candidates_per_retriever
    )
    timings["keyword"] = _ms(start)

    start = time.perf_counter()
    fused = reciprocal_rank_fusion([[cid for cid, _ in dense], [cid for cid, _ in keyword]])
    timings["fusion"] = _ms(start)
    if not fused:
        return RetrievalResult(candidates=[], timings_ms=timings)

    chunks = {
        chunk.id: chunk
        for chunk in await session.scalars(select(Chunk).where(Chunk.id.in_(list(fused))))
    }
    candidates: dict[uuid.UUID, Candidate] = {}
    for rank, (cid, score) in enumerate(fused.items(), start=1):
        chunk = chunks[cid]
        candidates[cid] = Candidate(
            chunk_id=cid,
            ordinal=chunk.ordinal,
            text=chunk.text,
            heading_path=list(chunk.heading_path or []),
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            bboxes=list(chunk.bboxes or []),
            fused_rank=rank,
            fused_score=round(score, 6),
        )
    for rank, (cid, score) in enumerate(dense, start=1):
        candidates[cid].dense_rank, candidates[cid].dense_score = rank, round(score, 6)
    for rank, (cid, score) in enumerate(keyword, start=1):
        candidates[cid].keyword_rank, candidates[cid].keyword_score = rank, round(score, 6)

    ordered = list(candidates.values())
    head = ordered[:rerank_top]
    reranker_error: str | None = None
    scores: list[float] | None = None
    if reranker is not None and head:
        start = time.perf_counter()
        try:
            scores = await reranker.rerank(question, [c.text for c in head])
        except Exception as exc:
            # The reranker refines an order that is already usable: if its model cannot
            # be loaded (offline first run, missing cache), answer from the fused order.
            logger.warning("reranker failed, using fused order: %s", exc)
            reranker_error = f"{type(exc).__name__}: {exc}"
        timings["rerank"] = _ms(start)
    if scores is not None:
        for candidate, score in zip(head, scores, strict=True):
            candidate.rerank_score = round(score, 6)
        for rank, candidate in enumerate(
            sorted(head, key=lambda c: c.rerank_score or 0.0, reverse=True), start=1
        ):
            candidate.rerank_rank = rank
        head.sort(key=lambda c: c.rerank_rank or 0)
    for candidate in head[:top_k]:
        candidate.selected = True

    return RetrievalResult(
        candidates=ordered,
        timings_ms=timings,
        reranker=reranker_name if scores is not None else None,
        reranker_error=reranker_error,
    )
