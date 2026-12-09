"""GraphRAG retrieval: local search around entities, global search over communities.

Both return numbered source passages (Postgres chunks), so a graph answer cites and
highlights passages in the PDF exactly like a vector answer, plus graph notes the model
may use to connect facts but not cite. The entities, relations and communities used
are kept as the answer path that the graph explorer draws.

- Local (Edge et al., 2024, "local search"): the question's nearest entities in the
  Neo4j vector index, their strongest relations and neighbours, the reports of their
  communities, and the chunks that mention them most.
- Global ("global search"): a map step asks the model which points of each top-level
  community report help answer the question, and scores them; the reduce step answers
  from the best points and the chunks behind the best communities.
"""

import asyncio
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from neo4j import AsyncDriver
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chunk
from app.graph import store
from app.providers.base import ChatMessage, ChatModel, Embedder, Usage
from app.retrieval.search import Candidate


@dataclass(slots=True)
class GraphRetrieval:
    """A graph search's passages and notes, plus the answer path and its cost."""

    passages: list[Candidate]
    notes: str
    entities: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    communities: list[dict[str, Any]] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)
    usage: Usage = field(default_factory=lambda: Usage(0, 0))

    def path(self) -> dict[str, Any]:
        """The entities, relations and communities used, stored as the answer path."""
        return {
            "entities": self.entities,
            "relations": self.relations,
            "communities": self.communities,
        }


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


async def load_passages(session: AsyncSession, ranked: list[tuple[str, float]]) -> list[Candidate]:
    """Chunks in the given order, as candidates marked selected."""
    if not ranked:
        return []
    ids = [uuid.UUID(cid) for cid, _ in ranked]
    chunks = {c.id: c for c in await session.scalars(select(Chunk).where(Chunk.id.in_(ids)))}
    passages = []
    for rank, (cid, score) in enumerate(ranked, start=1):
        chunk = chunks.get(uuid.UUID(cid))
        if chunk is None:  # the graph refers to chunks of an older run
            continue
        passages.append(
            Candidate(
                chunk_id=chunk.id,
                ordinal=chunk.ordinal,
                text=chunk.text,
                heading_path=list(chunk.heading_path or []),
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                bboxes=list(chunk.bboxes or []),
                fused_rank=rank,
                fused_score=round(score, 6),
                selected=True,
            )
        )
    return passages


def _entity_dict(e: store.EntityRecord, seed: bool) -> dict[str, Any]:
    return {
        "id": e.id,
        "name": e.name,
        "type": e.type,
        "description": e.description,
        "score": round(e.score, 4) if e.score is not None else None,
        "seed": seed,
    }


def _relation_dict(r: store.RelationRecord) -> dict[str, Any]:
    return {
        "id": r.id,
        "source_id": r.source_id,
        "target_id": r.target_id,
        "description": r.description,
        "weight": r.weight,
    }


async def local_search(
    session: AsyncSession,
    driver: AsyncDriver,
    embedder: Embedder,
    *,
    document_id: uuid.UUID,
    question: str,
    entities_k: int = 10,
    relations_k: int = 30,
    top_k: int = 6,
) -> GraphRetrieval:
    """Local search: start from the entities nearest the question and walk outwards.

    The seeds' strongest relations and their communities become notes; the chunks that
    mention the seeds or support those relations become the numbered passages."""
    timings: dict[str, float] = {}
    start = time.perf_counter()
    [vector] = await embedder.embed([question])
    timings["embed_query"] = _ms(start)

    start = time.perf_counter()
    seeds = await store.similar_entities(driver, document_id, vector, entities_k)
    timings["entity_search"] = _ms(start)
    if not seeds:
        return GraphRetrieval(passages=[], notes="", timings_ms=timings)

    start = time.perf_counter()
    seed_ids = [e.id for e in seeds]
    relations = await store.relations_around(driver, seed_ids, relations_k)
    neighbour_ids = list(
        dict.fromkeys(
            i for r in relations for i in (r.source_id, r.target_id) if i not in set(seed_ids)
        )
    )
    neighbours = await store.get_entities(driver, neighbour_ids)
    community_votes: dict[str, float] = defaultdict(float)
    for e in seeds:
        for cid in e.community_ids:
            community_votes[cid] += e.score or 0.0
    communities = [
        c
        for c in await store.get_communities(
            driver, sorted(community_votes, key=lambda c: -community_votes[c])
        )
        if c.level == 0 and len(c.entity_ids) > 1
    ][:3]
    timings["graph_walk"] = _ms(start)

    # Chunks that mention the seeds (weighted by similarity) or support their relations.
    chunk_scores: dict[str, float] = defaultdict(float)
    for e in seeds:
        for cid in e.chunk_ids:
            chunk_scores[cid] += e.score or 0.0
    max_weight = max((r.weight for r in relations), default=1.0) or 1.0
    for r in relations:
        for cid in r.chunk_ids:
            chunk_scores[cid] += 0.5 * r.weight / max_weight
    ranked = sorted(chunk_scores.items(), key=lambda kv: -kv[1])[:top_k]
    start = time.perf_counter()
    passages = await load_passages(session, ranked)
    timings["load_chunks"] = _ms(start)

    names = {e.id: e.name for e in [*seeds, *neighbours]}
    notes = "\n".join(
        [
            "Entities most related to the question:",
            *(f"- {e.name} ({e.type}): {e.description}" for e in seeds),
            "",
            "Relations:",
            *(
                f"- {names.get(r.source_id, '?')} -> {names.get(r.target_id, '?')}: {r.description}"
                for r in relations
            ),
            "",
            "Community reports:",
            *(f"- {c.title}: {c.summary}" for c in communities),
        ]
    )
    return GraphRetrieval(
        passages=passages,
        notes=notes,
        entities=[_entity_dict(e, True) for e in seeds]
        + [_entity_dict(e, False) for e in neighbours],
        relations=[_relation_dict(r) for r in relations],
        communities=[
            {
                "id": c.id,
                "title": c.title,
                "level": c.level,
                "summary": c.summary,
                "relevance": round(community_votes[c.id], 4),
                "points": [],
            }
            for c in communities
        ],
        timings_ms=timings,
    )


MAP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "point": {"type": "string"},
                    "score": {"type": "integer"},
                },
                "required": ["point", "score"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["points"],
    "additionalProperties": False,
}

MAP_SYSTEM_PROMPT = """\
You help answer a question about a whole document. You are given one report about a
group of related topics in that document. List the points from the report that help
answer the question, each in one sentence, with a score from 0 (useless) to 100
(essential). Return an empty list if the report does not help."""


async def global_search(
    session: AsyncSession,
    driver: AsyncDriver,
    chat: ChatModel,
    *,
    document_id: uuid.UUID,
    question: str,
    max_communities: int = 8,
    top_k: int = 6,
    concurrency: int = 4,
    max_tokens: int = 1024,
) -> GraphRetrieval:
    """Global search, map-reduce style over community reports.

    Map: the model scores the points of each top community report for this question
    (concurrently). Reduce: the best points become notes, and the chunks behind the
    best communities become the numbered passages."""
    timings: dict[str, float] = {}
    start = time.perf_counter()
    every = [c for c in await store.document_communities(driver, document_id) if c.size > 1]
    if not every:
        return GraphRetrieval(passages=[], notes="", timings_ms=timings)
    top_level = max(c.level for c in every)
    candidates = sorted(
        (c for c in every if c.level == top_level),
        key=lambda c: (-c.rating, -c.weight),
    )[:max_communities]
    timings["load_communities"] = _ms(start)

    limit = asyncio.Semaphore(concurrency)

    async def map_one(c: store.CommunityRecord) -> tuple[list[dict[str, Any]], Usage]:
        findings = "\n".join(f"- {f['summary']}: {f['explanation']}" for f in c.findings)
        report = f"Title: {c.title}\nSummary: {c.summary}\nFindings:\n{findings or '- (none)'}"
        async with limit:
            data, usage = await chat.complete_json(
                MAP_SYSTEM_PROMPT,
                [ChatMessage(role="user", content=f"{report}\n\nQuestion: {question}")],
                MAP_SCHEMA,
                max_tokens=max_tokens,
            )
        points = []
        for p in data.get("points") or []:
            try:
                score = min(max(int(p.get("score", 0)), 0), 100)
            except (TypeError, ValueError):
                score = 0
            if score > 0 and str(p.get("point", "")).strip():
                points.append({"point": str(p["point"]).strip(), "score": score})
        return points, usage

    start = time.perf_counter()
    mapped = await asyncio.gather(*(map_one(c) for c in candidates))
    timings["map"] = _ms(start)
    usage = Usage(sum(u.input_tokens for _, u in mapped), sum(u.output_tokens for _, u in mapped))
    relevance = {
        c.id: sum(p["score"] for p in points)
        for c, (points, _) in zip(candidates, mapped, strict=True)
    }
    useful = sorted((c for c in candidates if relevance[c.id] > 0), key=lambda c: -relevance[c.id])

    start = time.perf_counter()
    per_community = max(1, -(-top_k // max(len(useful[:3]), 1)))
    supporting = await store.community_chunks(driver, [c.id for c in useful[:3]], per_community)
    ranked: list[tuple[str, float]] = []
    seen: set[str] = set()
    for c in useful[:3]:
        for chunk_id, mentions in supporting.get(c.id, []):
            if chunk_id not in seen:
                seen.add(chunk_id)
                ranked.append((chunk_id, relevance[c.id] + mentions))
    passages = await load_passages(session, ranked[:top_k])
    timings["load_chunks"] = _ms(start)

    points = sorted(
        (
            (p["score"], c.title, p["point"])
            for c, (pts, _) in zip(candidates, mapped, strict=True)
            for p in pts
        ),
        reverse=True,
    )[:20]
    notes = "\n".join(
        [
            "Key points from community reports, most useful first:",
            *(f"- ({score}) [{title}] {point}" for score, title, point in points),
        ]
    )
    return GraphRetrieval(
        passages=passages,
        notes=notes if points else "",
        communities=[
            {
                "id": c.id,
                "title": c.title,
                "level": c.level,
                "summary": c.summary,
                "relevance": relevance[c.id],
                "points": [p["point"] for p in pts],
            }
            for c, (pts, _) in sorted(
                zip(candidates, mapped, strict=True), key=lambda pair: -relevance[pair[0].id]
            )
        ],
        timings_ms=timings,
        usage=usage,
    )
