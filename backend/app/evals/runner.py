"""Run an eval set: ingest the sample document once, then ask every question in every
strategy through the same code the app uses, and score the results.

Full runs go through `answer_question` (router, retrieval, generation, citation check),
exactly as the worker does. Retrieval-only runs stop after retrieval: no chat model is
needed for vector strategies, which is what the CI gate uses.
"""

import hashlib
import json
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
    """Which strategies to run and how (judge, retrieval only, router only, baseline...)."""

    strategies: list[AnswerMode]
    ks: tuple[int, ...] = (3, 6)
    judge: bool = True
    retrieval_only: bool = False
    rebuild: bool = False
    chunks: ChunkStrategy = ChunkStrategy.STRUCTURE
    # Route each question (Auto) without retrieving or answering. With a baseline, Auto's
    # scores are projected from the baseline answers of the mode it picks.
    router_only: bool = False
    # A previous run's JSON: its rows for strategies this run skips join the report, so
    # an Auto-only re-run is still compared with every strategy.
    baseline: Path | None = None
    # Answer sampling during the run. The app's own temperature by default (qwen3 is not
    # meant for greedy decoding), with a fixed seed so the same passages give the same
    # answer, and so the same judge score, from run to run.
    temperature: float | None = None
    seed: int = 0


@dataclass
class Row:
    """One question answered in one strategy, with every score."""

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
    route_type: str | None = None  # the router's question type (Auto only)
    projected: bool = False  # scores copied from the baseline (router-only runs)


@dataclass
class EvalRun:
    """A whole eval run: metadata and rows, saved as JSON."""

    meta: dict[str, Any]
    rows: list[Row]

    def as_dict(self) -> dict[str, Any]:
        return {"meta": self.meta, "rows": [asdict(r) for r in self.rows]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvalRun":
        known = set(Row.__dataclass_fields__)
        rows = [Row(**{k: v for k, v in raw.items() if k in known}) for raw in data["rows"]]
        return cls(meta=dict(data["meta"]), rows=rows)


def load_run(path: Path) -> EvalRun:
    """Read a saved run, used as a baseline for partial runs."""
    return EvalRun.from_dict(json.loads(path.read_text(encoding="utf-8")))


# Report order of the strategies.
ORDER = [m.value for m in AnswerMode]


def merge_baseline(run: EvalRun, baseline: EvalRun, source: Path) -> EvalRun:
    """Add the baseline's rows for the strategies this run did not measure, on the
    questions it asked, and say where they come from."""
    ran = set(run.meta["strategies"])
    asked = {r.question_id for r in run.rows}
    extra = [r for r in baseline.rows if r.strategy not in ran and r.question_id in asked]
    strategies = sorted(ran | {r.strategy for r in extra}, key=ORDER.index)
    meta = dict(run.meta)
    meta["strategies"] = strategies
    if extra:
        meta["baseline"] = {
            "path": str(source),
            "date": baseline.meta.get("date"),
            "chat": baseline.meta.get("chat"),
            # Runs before sampling was recorded used the app's default.
            "sampling": baseline.meta.get("sampling", "temperature 0.2 (app default)"),
            "strategies": sorted({r.strategy for r in extra}, key=ORDER.index),
        }
    return EvalRun(meta=meta, rows=run.rows + extra)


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


async def _decide(deps: AnswerDeps, document: Document, item: EvalQuestion) -> dict[str, Any]:
    decision = await choose_route(
        deps, Question(text=item.question, mode=AnswerMode.AUTO), document
    )
    return decision.as_dict()


def _route_only(row: Row, route: dict[str, Any], baseline: dict[tuple[str, str], Row]) -> None:
    """Record the router's decision and, when the baseline answered this question in the
    chosen mode, project Auto's scores from that answer."""
    row.mode = str(route["mode"])
    row.route_method, row.route_reason = route.get("method"), route.get("reason")
    row.route_type = route.get("question_type")
    row.latency_ms = route.get("ms")
    known = baseline.get((row.question_id, row.mode))
    if known is None or known.error:
        return
    row.projected = True
    row.recall, row.rr = dict(known.recall), known.rr
    row.evidence_ranks, row.passages = list(known.evidence_ranks), known.passages
    row.faithfulness, row.coverage = known.faithfulness, known.coverage
    row.input_tokens, row.output_tokens = known.input_tokens, known.output_tokens
    row.latency_ms = known.latency_ms


def pin_sampling(chat: Any, temperature: float | None, seed: int) -> str:
    """Fix the answer model's seed (and temperature, if given) for the run, where the
    provider supports it, and describe what the answers were sampled with."""
    if temperature is not None and hasattr(chat, "temperature"):
        chat.temperature = temperature
    if hasattr(chat, "seed"):
        chat.seed = seed
    current = getattr(chat, "temperature", None)
    if current is None:
        return "provider default"
    seed_now = getattr(chat, "seed", None)
    return f"temperature {current:g}" + (f", seed {seed_now}" if seed_now is not None else "")


async def run_eval(
    ctx: dict[str, Any],
    deps: AnswerDeps,
    eval_set: EvalSet,
    config: EvalConfig,
    log: Callable[[str], None] = print,
) -> EvalRun:
    """Index the eval document if needed, then ask every question in every strategy
    through the same retrieval and generation code the app uses, and score them."""
    settings, sessions = ctx["settings"], ctx["sessions"]
    needs_graph = config.router_only or any(
        s in GRAPH_MODES or s is AnswerMode.AUTO for s in config.strategies
    )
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
    judge = (
        deps.chat if config.judge and not config.retrieval_only and not config.router_only else None
    )
    sampling = pin_sampling(deps.chat, config.temperature, config.seed)
    baseline = load_run(config.baseline) if config.baseline else None
    baseline_rows = {(r.question_id, r.strategy): r for r in baseline.rows} if baseline else {}

    rows: list[Row] = []
    strategies = [AnswerMode.AUTO] if config.router_only else config.strategies
    total = len(eval_set.questions) * len(strategies)
    for item in eval_set.questions:
        for strategy in strategies:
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
                if config.router_only:
                    _route_only(row, await _decide(deps, document, item), baseline_rows)
                    rows.append(row)
                    log(f"{label}: {row.route_type} -> {row.mode}")
                    continue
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
                    row.route_type = route.get("question_type")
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
        "strategies": [s.value for s in strategies],
        "ks": list(config.ks),
        "top_k": deps.top_k,
        "retrieval_only": config.retrieval_only,
        "router_only": config.router_only,
        "chat": (
            None
            if config.retrieval_only or config.router_only
            else f"{chat.model} ({chat.provider})"
        ),
        "router_model": f"{chat.model} ({chat.provider})",
        "sampling": sampling,
        "num_ctx": getattr(chat, "num_ctx", None),
        "judge": f"{judge.model} ({judge.provider})" if judge else None,
        "embedder": getattr(deps.embedder, "model", type(deps.embedder).__name__),
        "reranker": deps.reranker_name if deps.reranker else None,
        "router": deps.router_method,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    run = EvalRun(meta=meta, rows=rows)
    if baseline is not None and config.baseline is not None:
        run = merge_baseline(run, baseline, config.baseline)
    return run
