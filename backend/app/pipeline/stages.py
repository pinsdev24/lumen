"""The real pipeline stages. The graph stages live in graph_stages.py."""

import asyncio
from functools import partial
from typing import Any

from sqlalchemy import delete, func, select, text, update

from app.db.models import Chunk, ChunkStrategy, Document, DocumentStatus
from app.pipeline import graph_stages
from app.pipeline.chunking import ChunkDraft, embedding_input, fixed_chunks, structure_chunks
from app.pipeline.events import Stage
from app.pipeline.parsing import ParsedDocument, parse_pdf
from app.workers.pipeline import StageContext, StageHandler


async def parse(ctx: StageContext) -> dict[str, Any]:
    """Parse the PDF into pages and text blocks, reporting progress page by page.

    Parsing is synchronous (Docling or pdfplumber), so it runs in a thread and hands
    progress back to the event loop through a queue."""
    deps = ctx.require_deps()
    loop = asyncio.get_running_loop()
    pages: asyncio.Queue[tuple[int, int] | None] = asyncio.Queue()

    def on_page(done: int, total: int) -> None:
        # Called from the parsing thread: hand progress to the event loop, in order.
        loop.call_soon_threadsafe(pages.put_nowait, (done, total))

    async def report() -> None:
        while (item := await pages.get()) is not None:
            done, total = item
            await ctx.progress(Stage.PARSE, done / total, f"page {done} of {total}")

    reporter = asyncio.create_task(report())
    try:
        parsed = await asyncio.to_thread(
            partial(parse_pdf, parser=deps.pdf_parser), deps.pdf_path, on_page
        )
    finally:
        # Every page event is emitted before the stage can complete.
        loop.call_soon_threadsafe(pages.put_nowait, None)
        await reporter
    async with deps.sessions() as session:
        await session.execute(
            update(Document)
            .where(Document.id == deps.document_id)
            .values(page_count=len(parsed.pages))
        )
        await session.commit()
    ctx.artifacts["parsed"] = parsed
    headings = parsed.headings
    return {
        "parser": parsed.parser,
        "pages": len(parsed.pages),
        "blocks": len(parsed.blocks),
        "headings": len(headings),
        "tables": len(parsed.tables),
        "figures": len(parsed.figures),
        "outline": [{"text": h.text, "level": h.level, "page": h.page} for h in headings[:12]],
    }


async def chunk(ctx: StageContext) -> dict[str, Any]:
    """Cut the parsed blocks with both strategies and replace the document's chunks."""
    deps = ctx.require_deps()
    parsed: ParsedDocument = ctx.artifacts["parsed"]
    if not parsed.blocks:
        raise ValueError("No text found. Scanned PDFs need OCR, which is turned off for now.")
    drafts: list[ChunkDraft] = [
        *fixed_chunks(
            parsed.blocks,
            max_tokens=int(ctx.config.get("fixed_chunk_tokens", 300)),
            overlap_tokens=int(ctx.config.get("fixed_chunk_overlap", 50)),
        ),
        *structure_chunks(
            parsed.blocks, max_tokens=int(ctx.config.get("structure_chunk_tokens", 400))
        ),
    ]
    async with deps.sessions() as session:
        # Re-processing a document replaces its chunks.
        await session.execute(delete(Chunk).where(Chunk.document_id == deps.document_id))
        session.add_all(
            Chunk(
                document_id=deps.document_id,
                strategy=ChunkStrategy(d.strategy),
                ordinal=d.ordinal,
                text=d.text,
                heading_path=d.heading_path,
                page_start=d.page_start,
                page_end=d.page_end,
                bboxes=[b.as_dict() for b in d.bboxes],
                token_count=d.token_count,
            )
            for d in drafts
        )
        await session.commit()
    summary: dict[str, Any] = {}
    for strategy in ("fixed", "structure"):
        sizes = [d.token_count for d in drafts if d.strategy == strategy]
        summary[strategy] = {
            "chunks": len(sizes),
            "avg_tokens": round(sum(sizes) / len(sizes)) if sizes else 0,
            "max_tokens": max(sizes, default=0),
        }
    return summary


async def embed(ctx: StageContext) -> dict[str, Any]:
    """Embed every chunk in batches, committing each batch so progress is real."""
    deps = ctx.require_deps()
    async with deps.sessions() as session:
        rows = (
            await session.execute(
                select(Chunk.id, Chunk.text, Chunk.heading_path)
                .where(Chunk.document_id == deps.document_id)
                .order_by(Chunk.strategy, Chunk.ordinal)
            )
        ).all()
    total = len(rows)
    size = deps.embed_batch_size
    for start in range(0, total, size):
        batch = rows[start : start + size]
        inputs = [embedding_input(body, path) for _, body, path in batch]
        vectors = await deps.embedder.embed(inputs)
        async with deps.sessions() as session:
            for (chunk_id, _, _), vector in zip(batch, vectors, strict=True):
                await session.execute(
                    update(Chunk).where(Chunk.id == chunk_id).values(embedding=vector)
                )
            await session.commit()
        done = min(start + size, total)
        await ctx.progress(Stage.EMBED, done / total, f"{done} of {total} chunks")
    return {
        "chunks": total,
        "model": getattr(deps.embedder, "model", type(deps.embedder).__name__),
        "dimensions": deps.embedder.dimensions,
    }


async def index(ctx: StageContext) -> dict[str, Any]:
    """Refresh index statistics and mark the document ready for vector questions."""
    deps = ctx.require_deps()
    async with deps.sessions() as session:
        # Fresh statistics so the planner uses the HNSW and GIN indexes right away.
        await session.execute(text("ANALYZE chunks"))
        searchable = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == deps.document_id, Chunk.embedding.is_not(None))
        )
        # Vector questions work from here on, while the graph stages run.
        await session.execute(
            update(Document)
            .where(Document.id == deps.document_id)
            .values(status=DocumentStatus.READY)
        )
        await session.commit()
    return {"searchable_chunks": searchable or 0, "indexes": ["hnsw (cosine)", "gin (full-text)"]}


HANDLERS: dict[Stage, StageHandler] = {
    Stage.PARSE: parse,
    Stage.CHUNK: chunk,
    Stage.EMBED: embed,
    Stage.INDEX: index,
    Stage.EXTRACT_GRAPH: graph_stages.extract_graph,
    Stage.RESOLVE_ENTITIES: graph_stages.resolve_entities,
    Stage.COMMUNITIES: graph_stages.communities,
    Stage.SUMMARIZE: graph_stages.summarize,
}
