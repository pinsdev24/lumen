"""Run an eval set: ingest the sample document once, then ask every question in every
strategy through the same code the app uses, and score the results.

Full runs go through `answer_question` (router, retrieval, generation, citation check),
exactly as the worker does. Retrieval-only runs stop after retrieval: no chat model is
needed for vector strategies, which is what the CI gate uses.
"""

import hashlib
import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.db.models import (
    AnswerMode,
    Chunk,
    ChunkStrategy,
    Document,
    DocumentStatus,
    GraphStatus,
    Question,
)
from app.evals.evalset import EvalQuestion, EvalSet
from app.evals.judge import grade
from app.evals.metrics import evidence_ranks, recall_at_k, reciprocal_rank
from app.generation.answer import AnswerDeps, answer_question, choose_route, retrieve_for_mode
from app.services.documents import start_run
from app.services.questions import ask

# The strategy each question type is expected to suit (Han et al., 2025).
EXPECTED: dict[str, AnswerMode] = {
    "fact": AnswerMode.VECTOR,
    "multi_hop": AnswerMode.GRAPH_LOCAL,
    "theme": AnswerMode.GRAPH_GLOBAL,
}
GRAPH_MODES = frozenset({AnswerMode.GRAPH_LOCAL, AnswerMode.GRAPH_GLOBAL, AnswerMode.FUSED})


class _NoQueue:
    """Questions are answered inline, not by a worker."""

    async def enqueue_job(self, *args: Any, **kwargs: Any) -> None:
        return None


@dataclass
class EvalConfig:
    strategies: list[AnswerMode]
    ks: tuple[int, ...] = (3, 6)
    judge: bool = True
    retrieval_only: bool = False
    rebuild: bool = False
    chunks: ChunkStrategy = ChunkStrategy.STRUCTURE


@dataclass
class Row:
    question_id: str
    type: str
    question: str
    strategy: str  # requested: auto, vector, ...
    mode: str  # used (the router's choice for auto)
    route_method: str | None
    route_reason: str | None
    recall: dict[str, float]  # "3" -> recall@3
    rr: float
    evidence_ranks: list[int | None]
    passages: int
    faithfulness: float | None = None
    coverage: float | None = None
    claims: list[dict[str, Any]] = field(default_factory=list)
    answer: str = ""
    citations: int = 0
    invalid_citations: int = 0
    latency_ms: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


@dataclass
class EvalRun:
    meta: dict[str, Any]
    rows: list[Row]

    def as_dict(self) -> dict[str, Any]:
        return {"meta": self.meta, "rows": [asdict(r) for r in self.rows]}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


async def prepare_document(
    ctx: dict[str, Any],
    pdf: Path,
    *,
    needs_graph: bool,
    rebuild: bool,
    log: Callable[[str], None],
) -> uuid.UUID:
    """The eval document, ingested once and reused while its indexes are ready."""
    from app.workers.settings import run_pipeline  # the worker module imports evals' deps

    settings, sessions = ctx["settings"], ctx["sessions"]
    sha = _sha256(pdf)
    stored = Path(settings.storage_dir) / f"{sha}.pdf"
    stored.parent.mkdir(parents=True, exist_ok=True)
    if not stored.exists():
        shutil.copyfile(pdf, stored)
    async with sessions() as session:
        document = await session.scalar(select(Document).where(Document.sha256 == sha))
        if document is None:
            document = Document(filename=pdf.name, sha256=sha)
            session.add(document)
            await session.flush()
        ready = document.status is DocumentStatus.READY and (
            not needs_graph or document.graph_status is GraphStatus.READY
        )
        document_id: uuid.UUID = document.id
        if ready and not rebuild:
            await session.commit()
            log(f"Reusing {pdf.name}: indexes are ready.")
            return document_id
        run = await start_run(session, _NoQueue(), settings, document)  # type: ignore[arg-type]
        run_id = run.id
    log(f"Ingesting {pdf.name} (this builds the vector index and the graph)...")
    start = time.perf_counter()
    ok = await run_pipeline(ctx, str(run_id))
    async with sessions() as session:
        document = await session.get(Document, document_id)
        assert document is not None
        if document.status is not DocumentStatus.READY:
            raise RuntimeError(f"Ingestion failed (run {run_id}); see the Pipeline tab.")
        if needs_graph and document.graph_status is not GraphStatus.READY:
            raise RuntimeError(
                f"The knowledge graph is {document.graph_status.value} (run {run_id}). "
                "Graph strategies need it; run vector strategies only or fix the model."
            )
    log(f"Ingested in {time.perf_counter() - start:.0f} s{'' if ok else ' (with failures)'}.")
    return document_id


def _passage_texts(retrieval: dict[str, Any]) -> list[str]:
    by_id = {c["chunk_id"]: c["text"] for c in retrieval.get("candidates") or []}
    return [by_id[cid] for cid in retrieval.get("selected") or [] if cid in by_id]


async def _retrieve_only(
    deps: AnswerDeps,
    document: Document,
    item: EvalQuestion,
    strategy: AnswerMode,
    chunks: ChunkStrategy,
) -> tuple[str, dict[str, Any] | None, dict[str, Any], float]:
    start = time.perf_counter()
    route: dict[str, Any] | None = None
    mode = strategy
    if strategy is AnswerMode.AUTO:
        decision = await choose_route(
            deps, Question(text=item.question, mode=AnswerMode.AUTO), document
        )
        mode, route = decision.mode, decision.as_dict()
    timings: dict[str, float] = {}
    _, _, retrieval, _ = await retrieve_for_mode(
        deps, mode, document.id, item.question, chunks, timings
    )
    return mode.value, route, retrieval, (time.perf_counter() - start) * 1000


async def run_eval(
    ctx: dict[str, Any],
    deps: AnswerDeps,
    eval_set: EvalSet,
    config: EvalConfig,
    log: Callable[[str], None] = print,
) -> EvalRun:
    settings, sessions = ctx["settings"], ctx["sessions"]
    needs_graph = any(s in GRAPH_MODES or s is AnswerMode.AUTO for s in config.strategies)
    if not settings.graph_enabled:
        needs_graph = False
    document_id = await prepare_document(
        ctx, eval_set.document, needs_graph=needs_graph, rebuild=config.rebuild, log=log
    )
    async with sessions() as session:
        document = await session.get(Document, document_id)
        assert document is not None
        chunk_count = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == document_id, Chunk.strategy == config.chunks)
        )
        session.expunge(document)
    judge = deps.chat if config.judge and not config.retrieval_only else None

    rows: list[Row] = []
    total = len(eval_set.questions) * len(config.strategies)
    for item in eval_set.questions:
        for strategy in config.strategies:
            label = f"[{len(rows) + 1}/{total}] {item.id} {strategy.value}"
            row = Row(
                question_id=item.id,
                type=item.type,
                question=item.question,
                strategy=strategy.value,
                mode=strategy.value,
                route_method=None,
                route_reason=None,
                recall={},
                rr=0.0,
                evidence_ranks=[],
                passages=0,
            )
            try:
                if config.retrieval_only:
                    mode, route, retrieval, latency = await _retrieve_only(
                        deps, document, item, strategy, config.chunks
                    )
                    row.mode, row.latency_ms = mode, round(latency, 2)
                else:
                    async with sessions() as session:
                        question = await ask(
                            session,
                            _NoQueue(),  # type: ignore[arg-type]
                            settings,
                            document_id,
                            item.question,
                            config.chunks,
                            strategy,
                        )
                    await answer_question(deps, question.id)
                    async with sessions() as session:
                        stored = await session.get(Question, question.id)
                        assert stored is not None
                    if stored.error:
                        row.error = stored.error
                    route, retrieval = stored.route or None, stored.retrieval or {}
                    row.mode = stored.mode.value
                    row.answer = stored.answer
                    row.citations = len(stored.citations or [])
                    row.invalid_citations = len(stored.invalid_citations or [])
                    row.latency_ms = (stored.timings or {}).get("total")
                    row.input_tokens = (stored.usage or {}).get("input_tokens", 0)
                    row.output_tokens = (stored.usage or {}).get("output_tokens", 0)
                if route:
                    row.route_method, row.route_reason = route.get("method"), route.get("reason")
                passages = _passage_texts(retrieval)
                ranks = evidence_ranks(passages, item.evidence)
                row.passages, row.evidence_ranks = len(passages), ranks
                row.recall = {str(k): recall_at_k(ranks, k) for k in config.ks}
                row.rr = reciprocal_rank(ranks)
                if judge is not None and row.answer and not row.error:
                    graded = await grade(
                        judge, item.question, row.answer, passages, item.key_points
                    )
                    row.faithfulness, row.coverage = graded.faithfulness, graded.coverage
                    row.claims = graded.claims
            except Exception as exc:  # one failure must not lose the whole run
                row.error = f"{type(exc).__name__}: {exc}"
            rows.append(row)
            k = str(config.ks[-1])
            status = row.error or (
                f"{row.mode} recall@{k}={row.recall.get(k, 0):.2f} rr={row.rr:.2f}"
                + (f" cov={row.coverage:.2f}" if row.coverage is not None else "")
            )
            log(f"{label}: {status}")

    chat = deps.chat
    meta: dict[str, Any] = {
        "eval_set": eval_set.name,
        "document": eval_set.document.name,
        "document_id": str(document_id),
        "chunks": config.chunks.value,
        "chunk_count": chunk_count,
        "strategies": [s.value for s in config.strategies],
        "ks": list(config.ks),
        "top_k": deps.top_k,
        "retrieval_only": config.retrieval_only,
        "chat": None if config.retrieval_only else f"{chat.model} ({chat.provider})",
        "judge": f"{judge.model} ({judge.provider})" if judge else None,
        "embedder": getattr(deps.embedder, "model", type(deps.embedder).__name__),
        "reranker": deps.reranker_name if deps.reranker else None,
        "router": deps.router_method,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return EvalRun(meta=meta, rows=rows)
