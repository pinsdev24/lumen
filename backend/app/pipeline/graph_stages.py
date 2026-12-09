"""GraphRAG stages: extract, resolve, detect communities, write community reports.

They run after the vector index, so the document already answers vector questions.
The knowledge graph is written to Neo4j as soon as entities are resolved, then enriched
with communities and their reports.
"""

import asyncio
from collections import Counter
from typing import Any

from sqlalchemy import select, update

from app.db.models import Chunk, ChunkStrategy, Document, GraphStatus
from app.graph import store
from app.graph.communities import CommunityResult, detect, name_without_report, write_report
from app.graph.extraction import ChunkExtraction, extract_chunk
from app.graph.resolution import ResolvedGraph, resolve
from app.pipeline.events import Stage
from app.providers.base import Usage
from app.workers.pipeline import PipelineDeps, StageContext


def _skip_reason(ctx: StageContext) -> str | None:
    deps = ctx.require_deps()
    if not deps.graph_enabled:
        return "graph building is turned off (GRAPH_ENABLED=false)"
    if deps.chat is None or deps.graph is None:
        return "no chat model or Neo4j connection configured"
    extract = ctx.outputs.get(Stage.EXTRACT_GRAPH)
    if extract and extract.get("skipped"):
        return str(extract.get("reason", "skipped"))
    return None


async def _set_graph_status(deps: PipelineDeps, status: GraphStatus) -> None:
    async with deps.sessions() as session:
        await session.execute(
            update(Document).where(Document.id == deps.document_id).values(graph_status=status)
        )
        await session.commit()


def _tokens(usages: list[Usage]) -> dict[str, int]:
    return {
        "input": sum(u.input_tokens for u in usages),
        "output": sum(u.output_tokens for u in usages),
    }


async def extract_graph(ctx: StageContext) -> dict[str, Any]:
    """Extract entities and relations from every structure chunk, a few chunks at a time.

    A failed chunk is counted and skipped; the stage fails only if every chunk does."""
    deps = ctx.require_deps()
    if reason := _skip_reason(ctx):
        await _set_graph_status(deps, GraphStatus.SKIPPED)
        return {"skipped": True, "reason": reason}
    assert deps.chat is not None
    chat = deps.chat
    await _set_graph_status(deps, GraphStatus.BUILDING)
    async with deps.sessions() as session:
        rows = (
            await session.execute(
                select(Chunk.id, Chunk.text, Chunk.heading_path)
                .where(
                    Chunk.document_id == deps.document_id,
                    Chunk.strategy == ChunkStrategy.STRUCTURE,
                )
                .order_by(Chunk.ordinal)
            )
        ).all()
    total = len(rows)
    limit = asyncio.Semaphore(deps.graph_concurrency)

    async def one(chunk_id: Any, text: str, heading: list[str]) -> ChunkExtraction:
        async with limit:
            return await extract_chunk(
                chat, chunk_id, text, list(heading or []), max_tokens=deps.structured_max_tokens
            )

    tasks = [asyncio.create_task(one(*row)) for row in rows]
    extractions: list[ChunkExtraction] = []
    errors: list[str] = []
    entities_so_far = 0
    for done, finished in enumerate(asyncio.as_completed(tasks), start=1):
        try:
            extraction = await finished
            extractions.append(extraction)
            entities_so_far += len(extraction.entities)
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
        await ctx.progress(
            Stage.EXTRACT_GRAPH,
            done / total,
            f"{done} of {total} chunks, {entities_so_far} entity mentions",
        )
    if total and not extractions:
        raise RuntimeError(f"extraction failed for every chunk: {errors[0]}")
    ctx.artifacts["extractions"] = extractions
    types = Counter(e.type for x in extractions for e in x.entities)
    return {
        "chunks": total,
        "failed_chunks": len(errors),
        "errors": errors[:3],
        "entity_mentions": sum(len(x.entities) for x in extractions),
        "relation_mentions": sum(len(x.relations) for x in extractions),
        "dropped_relations": sum(x.dropped_relations for x in extractions),
        "types": dict(types.most_common()),
        "model": chat.model,
        "tokens": _tokens([x.usage for x in extractions]),
    }


async def resolve_entities(ctx: StageContext) -> dict[str, Any]:
    """Merge mentions into entities and write the graph to Neo4j."""
    deps = ctx.require_deps()
    if reason := _skip_reason(ctx):
        return {"skipped": True, "reason": reason}
    assert deps.graph is not None
    extractions: list[ChunkExtraction] = ctx.artifacts["extractions"]
    resolved = await resolve(deps.document_id, extractions, deps.embedder)
    await ctx.progress(Stage.RESOLVE_ENTITIES, 0.5, "writing the graph to Neo4j")
    await store.write_entities(
        deps.graph, deps.document_id, deps.filename, resolved.entities, resolved.relations
    )
    ctx.artifacts["resolved"] = resolved
    by_reason = Counter(m.reason.split(" 0.")[0] for m in resolved.merges)
    return {
        "mentions": resolved.raw_entities,
        "entities": len(resolved.entities),
        "relations": len(resolved.relations),
        "merged": resolved.raw_entities - len(resolved.entities),
        "merge_reasons": dict(by_reason),
        "merges": [
            {"kept": m.kept, "merged": m.merged, "reason": m.reason}
            for m in resolved.merges
            if m.reason != "same name"
        ][:8],
        "top_entities": [
            {"name": e.name, "type": e.type, "mentions": e.mentions} for e in resolved.entities[:8]
        ],
    }


async def communities(ctx: StageContext) -> dict[str, Any]:
    """Detect communities with Leiden and store them in Neo4j."""
    deps = ctx.require_deps()
    if reason := _skip_reason(ctx):
        return {"skipped": True, "reason": reason}
    assert deps.graph is not None
    resolved: ResolvedGraph = ctx.artifacts["resolved"]
    result = detect(deps.document_id, resolved.entities, resolved.relations)
    await store.write_communities(deps.graph, deps.document_id, result.communities)
    ctx.artifacts["communities"] = result
    per_level = Counter(c.level for c in result.communities)
    sizes = sorted((len(c.entity_ids) for c in result.communities if c.level == 0), reverse=True)
    return {
        "algorithm": "leiden (modularity)",
        "levels": result.levels,
        "communities": {f"level_{k}": v for k, v in sorted(per_level.items())},
        "modularity": result.modularity,
        "largest": sizes[:8],
        "singletons": sum(1 for s in sizes if s == 1),
    }


async def summarize(ctx: StageContext) -> dict[str, Any]:
    """Write a report for the largest communities, coarse level first, then mark the
    graph ready. Communities without a report are named after their main entity."""
    deps = ctx.require_deps()
    if reason := _skip_reason(ctx):
        return {"skipped": True, "reason": reason}
    assert deps.graph is not None and deps.chat is not None
    chat = deps.chat
    resolved: ResolvedGraph = ctx.artifacts["resolved"]
    result: CommunityResult = ctx.artifacts["communities"]
    entities = {e.id: e for e in resolved.entities}
    worth = sorted(
        (c for c in result.communities if len(c.entity_ids) >= 2),
        key=lambda c: (c.level == 0, -c.weight),  # coarse level first: global search reads it
    )[: deps.graph_max_reports]
    chosen = {c.id for c in worth}
    for community in result.communities:
        if community.id not in chosen:
            name_without_report(community, entities)

    limit = asyncio.Semaphore(deps.graph_concurrency)
    usages: list[Usage] = []
    errors: list[str] = []

    async def one(community: Any) -> Usage:
        async with limit:
            return await write_report(
                chat, community, entities, resolved.relations, max_tokens=deps.structured_max_tokens
            )

    tasks = {asyncio.create_task(one(c)): c for c in worth}
    for done, finished in enumerate(asyncio.as_completed(list(tasks)), start=1):
        try:
            usages.append(await finished)
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
        await ctx.progress(
            Stage.SUMMARIZE, done / max(len(worth), 1), f"{done} of {len(worth)} reports"
        )
    for community in worth:
        if not community.title:  # its report failed: fall back to the main entity
            name_without_report(community, entities)
    await store.update_reports(deps.graph, result.communities)
    await _set_graph_status(deps, GraphStatus.READY)
    top = sorted(result.communities, key=lambda c: (-c.rating, -c.weight))
    return {
        "reports": len(usages),
        "failed_reports": len(errors),
        "errors": errors[:3],
        "titles": [
            {"title": c.title, "level": c.level, "size": len(c.entity_ids), "rating": c.rating}
            for c in top[:6]
        ],
        "tokens": _tokens(usages),
    }
