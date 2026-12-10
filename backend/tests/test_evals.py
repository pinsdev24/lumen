"""Evals: metrics, eval set loading, reports, and a retrieval-only run end to end."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import AnswerMode
from app.evals.evalset import InvalidEvalSet, load_eval_set
from app.evals.metrics import evidence_ranks, recall_at_k, reciprocal_rank
from app.evals.report import check, to_markdown
from app.evals.runner import EvalConfig, EvalRun, Row, run_eval
from app.generation.answer import AnswerDeps
from app.pipeline.parsing import ParserName
from tests.db import db  # noqa: F401  (fixture)
from tests.fakes import FakeChat, FakeEmbedder
from tests.pdfs import write_sample_pdf

Sessions = async_sessionmaker[AsyncSession]
SETS = Path(__file__).parent.parent / "evals" / "sets"


def test_evidence_ranks_ignore_case_and_spacing() -> None:
    passages = ["Nothing here.", "It was  FOUNDED\nin 1987 by farmers.", "Founded in 1987"]
    ranks = evidence_ranks(passages, ["It was founded in 1987", "a missing phrase"])
    assert ranks == [2, None]
    assert recall_at_k(ranks, 1) == 0.0
    assert recall_at_k(ranks, 3) == 0.5
    assert reciprocal_rank(ranks) == 0.5
    assert reciprocal_rank([None]) == 0.0


def test_the_committed_eval_set_loads_and_every_type_is_covered() -> None:
    eval_set = load_eval_set(SETS / "saltmarsh.yaml")
    assert eval_set.document.name == "saltmarsh-annual-report.pdf"
    assert eval_set.document.exists()
    kinds = {q.type for q in eval_set.questions}
    assert kinds == {"fact", "multi_hop", "theme"}
    assert all(q.evidence and q.key_points for q in eval_set.questions)


@pytest.mark.parametrize(
    "parser", ["pdfplumber", pytest.param("docling", marks=pytest.mark.docling)]
)
def test_evidence_phrases_are_quotes_from_the_sample_document(parser: ParserName) -> None:
    from app.evals.metrics import normalize
    from app.pipeline.chunking import fixed_chunks, structure_chunks
    from app.pipeline.parsing import parse_pdf

    eval_set = load_eval_set(SETS / "saltmarsh.yaml")
    parsed = parse_pdf(eval_set.document, parser=parser)
    for chunks in (structure_chunks(parsed.blocks), fixed_chunks(parsed.blocks)):
        texts = [normalize(c.text) for c in chunks]
        for q in eval_set.questions:
            for phrase in q.evidence:
                assert any(normalize(phrase) in t for t in texts), (q.id, phrase)


def test_a_broken_eval_set_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("document: x.pdf\nquestions:\n  - {id: a, type: poem, question: Why}\n")
    with pytest.raises(InvalidEvalSet, match="unknown type"):
        load_eval_set(path)


def _row(qid: str, kind: str, strategy: str, mode: str, recall: float, rr: float) -> Row:
    return Row(
        question_id=qid,
        type=kind,
        question="?",
        strategy=strategy,
        mode=mode,
        route_method="rules" if strategy == "auto" else None,
        route_reason=None,
        recall={"3": recall},
        rr=rr,
        evidence_ranks=[],
        passages=6,
        latency_ms=100.0,
    )


def test_report_marks_the_best_strategy_and_scores_the_router() -> None:
    run = EvalRun(
        meta={
            "eval_set": "t",
            "document": "t.pdf",
            "chunk_count": 9,
            "chunks": "structure",
            "top_k": 6,
            "chat": None,
            "embedder": "e",
            "reranker": None,
            "router": "rules",
            "judge": None,
            "date": "2026-12-08",
            "strategies": ["auto", "vector", "graph_global"],
            "ks": [3],
            "retrieval_only": True,
        },
        rows=[
            _row("f1", "fact", "auto", "vector", 1.0, 1.0),
            _row("f1", "fact", "vector", "vector", 1.0, 1.0),
            _row("f1", "fact", "graph_global", "graph_global", 0.0, 0.0),
            _row("t1", "theme", "auto", "vector", 0.25, 0.5),
            _row("t1", "theme", "vector", "vector", 0.25, 0.5),
            _row("t1", "theme", "graph_global", "graph_global", 0.75, 1.0),
        ],
    )
    report = to_markdown(run)
    assert "| Vector | **100%** | n/a | 25% | **62%** |" in report
    assert "| Graph: global | 0% | n/a | **75%** | 38% |" in report
    assert "sent 50% of 2 questions" in report
    assert "| Theme | Vector | 1 |" in report
    assert "MRR: Auto 0.75, best single strategy 0.75, oracle" in report
    assert "(best strategy per question) 1.00" in report
    assert check(run, {"vector": {"fact": {"recall@3": 0.9}}}) == []
    assert check(run, {"vector": {"theme": {"recall@3": 0.5}}}) == [
        "vector/theme/recall@3: 0.250 < 0.5"
    ]
    assert "not measured" in check(run, {"fused": {"fact": {"mrr": 0.1}}})[0]


async def test_a_retrieval_only_run_ingests_once_and_scores_vector_search(
    db: Sessions,  # noqa: F811
    redis: Redis,
    tmp_path: Path,
) -> None:
    pdf = write_sample_pdf(tmp_path / "sample.pdf")
    set_file = tmp_path / "sample.yaml"
    set_file.write_text(
        "document: sample.pdf\n"
        "questions:\n"
        "  - id: q1\n    type: fact\n    question: What does section 2 say?\n"
        "    evidence: ['Paragraph 2.1']\n    key_points: ['x']\n"
        "  - id: q2\n    type: theme\n    question: What is it about?\n"
        "    evidence: ['Paragraph 1.1', 'Paragraph 3.1']\n    key_points: ['y']\n"
    )
    assert pdf.parent == set_file.parent
    settings = Settings(
        environment="test", storage_dir=str(tmp_path / "store"), graph_enabled=False
    )
    chat = FakeChat("unused")
    ctx: dict[str, Any] = {
        "settings": settings,
        "sessions": db,
        "redis": redis,
        "embedder": FakeEmbedder(),
        "chat": chat,
        "graph": None,
    }
    deps = AnswerDeps(
        sessions=db, redis=redis, embedder=FakeEmbedder(), reranker=None, chat=chat, top_k=6
    )
    config = EvalConfig(
        strategies=[AnswerMode.VECTOR, AnswerMode.AUTO], ks=(3, 6), retrieval_only=True
    )
    logs: list[str] = []

    run = await run_eval(ctx, deps, load_eval_set(set_file), config, log=logs.append)
    again = await run_eval(ctx, deps, load_eval_set(set_file), config, log=logs.append)

    assert any(line.startswith("Ingesting") for line in logs)
    assert any(line.startswith("Reusing") for line in logs)
    assert run.meta["document_id"] == again.meta["document_id"]
    assert uuid.UUID(run.meta["document_id"])
    assert [r.error for r in run.rows] == [None] * 4
    auto = [r for r in run.rows if r.strategy == "auto"]
    assert {r.mode for r in auto} == {"vector"}  # no graph: the router falls back
    assert all(r.passages > 0 for r in run.rows)
    assert all(0.0 <= r.recall["6"] <= 1.0 for r in run.rows)
    assert chat.prompts == [] and chat.json_prompts == []  # retrieval only: no model calls


def _meta(strategies: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "eval_set": "t",
        "document": "t.pdf",
        "chunk_count": 9,
        "chunks": "structure",
        "top_k": 6,
        "chat": "m (ollama)",
        "embedder": "e",
        "reranker": None,
        "router": "model",
        "judge": "m (ollama)",
        "date": "2026-12-09",
        "strategies": strategies,
        "ks": [3],
        "retrieval_only": False,
        **extra,
    }


def _graded(qid: str, kind: str, strategy: str, mode: str, coverage: float) -> Row:
    row = _row(qid, kind, strategy, mode, coverage, coverage)
    row.coverage, row.faithfulness = coverage, 1.0
    if strategy == "auto":
        row.route_type = "mixed" if mode == "fused" else kind
    return row


def test_an_auto_only_run_is_compared_with_the_baseline(tmp_path: Path) -> None:
    from app.evals.runner import load_run, merge_baseline

    baseline = EvalRun(
        meta=_meta(["auto", "vector", "fused"], date="2026-12-01"),
        rows=[
            _graded("m1", "multi_hop", "auto", "vector", 0.0),
            _graded("m1", "multi_hop", "vector", "vector", 0.0),
            _graded("m1", "multi_hop", "fused", "fused", 1.0),
            _graded("x9", "theme", "vector", "vector", 1.0),  # not asked in the new run
        ],
    )
    path = tmp_path / "t.json"
    import json

    path.write_text(json.dumps(baseline.as_dict()))
    new = EvalRun(meta=_meta(["auto"]), rows=[_graded("m1", "multi_hop", "auto", "fused", 1.0)])
    merged = merge_baseline(new, load_run(path), path)

    assert merged.meta["strategies"] == ["auto", "vector", "fused"]
    assert [(r.strategy, r.coverage) for r in merged.rows] == [
        ("auto", 1.0),
        ("vector", 0.0),
        ("fused", 1.0),
    ]
    report = to_markdown(merged)
    assert f"Vector, Fused: from the earlier run in `{path}` (2026-12-01" in report
    assert "Key-point coverage: Auto 100%, best single strategy 100%" in report
    assert "hedged 100% as mixed (fused), and sent 0 multi-hop or theme" in report


def test_partial_runs_never_overwrite_the_full_run() -> None:
    from app.evals.run import output_suffix

    auto = [AnswerMode.AUTO]
    every = list(AnswerMode)
    assert output_suffix(EvalConfig(strategies=every)) == ""
    assert output_suffix(EvalConfig(strategies=auto)) == "-auto"
    vector = EvalConfig(strategies=[AnswerMode.VECTOR], retrieval_only=True)
    assert output_suffix(vector) == "-vector-retrieval"
    assert output_suffix(EvalConfig(strategies=every, router_only=True)) == "-router"


def test_router_only_projects_scores_from_the_baseline() -> None:
    from app.evals.runner import _route_only

    known = _graded("t1", "theme", "fused", "fused", 0.75)
    known.latency_ms = 80_000.0
    row = _row("t1", "theme", "auto", "auto", 0.0, 0.0)
    route = {"mode": "fused", "method": "model", "reason": "r", "question_type": "mixed"}
    _route_only(row, route, {("t1", "fused"): known})
    assert (row.mode, row.route_type, row.coverage, row.projected) == ("fused", "mixed", 0.75, True)
    assert row.latency_ms == 80_000.0

    unseen = _row("h1", "fact", "auto", "auto", 0.0, 0.0)
    _route_only(unseen, {"mode": "vector", "question_type": "fact", "ms": 900.0}, {})
    assert not unseen.projected and unseen.coverage is None
    report = to_markdown(
        EvalRun(
            meta=_meta(["auto"], router_only=True, chat=None, judge=None, router_model="m"),
            rows=[unseen],
        )
    )
    assert "Only the routing is scored." in report
    assert "## MRR" not in report and "## Cost" not in report
    assert "classified 100% as their labelled type" in report


def test_the_held_out_router_set_loads_without_evidence() -> None:
    held_out = load_eval_set(SETS / "saltmarsh-heldout.yaml", require_evidence=False)
    assert {q.type for q in held_out.questions} == {"fact", "multi_hop", "theme"}
    tuned = {q.question for q in load_eval_set(SETS / "saltmarsh.yaml").questions}
    assert not tuned & {q.question for q in held_out.questions}
    with pytest.raises(InvalidEvalSet, match="needs evidence"):
        load_eval_set(SETS / "saltmarsh-heldout.yaml")


def test_runs_pin_answer_sampling_and_say_so() -> None:
    from app.evals.runner import pin_sampling
    from app.providers.ollama import OllamaChat

    chat = OllamaChat("http://x", "m", num_ctx=8192)
    assert pin_sampling(chat, None, 0) == "temperature 0.2, seed 0"
    assert pin_sampling(chat, 0.0, 7) == "temperature 0, seed 7"
    assert (chat.temperature, chat.seed) == (0.0, 7)
    assert chat._options(chat.temperature, 10) == {
        "temperature": 0.0,
        "num_predict": 10,
        "seed": 7,
        "num_ctx": 8192,
    }
    assert pin_sampling(object(), 0.0, 0) == "provider default"


def test_the_report_shows_repeatability_and_a_sampling_mismatch(tmp_path: Path) -> None:
    from app.evals.runner import merge_baseline

    rows = [
        _graded("m1", "multi_hop", "auto", "graph_local", 0.0),
        _graded("m1", "multi_hop", "graph_local", "graph_local", 1.0),
        _graded("f1", "fact", "auto", "vector", 1.0),
        _graded("f1", "fact", "vector", "vector", 1.0),
    ]
    for row in rows:
        row.answer = "same" if row.question_id == "f1" else f"answer {row.strategy}"
    one_run = EvalRun(meta=_meta(["auto", "vector", "graph_local"], sampling="t0"), rows=rows)
    report = to_markdown(one_run)
    assert "Repeatability: on 1 of 2 questions Auto's answer was word for word the answer" in report
    assert (
        "coverage matched on 1. Scored with those strategies' answers instead, Auto's "
        "routes reach 100%." in report
    )

    baseline = EvalRun(meta=_meta(["vector", "graph_local"]), rows=rows[1::2])
    new = EvalRun(meta=_meta(["auto"], sampling="temperature 0, seed 0"), rows=rows[0::2])
    merged = to_markdown(merge_baseline(new, baseline, tmp_path / "b.json"))
    assert "temperature 0.2 (app default)), not re-run." in merged
    assert "not directly comparable" in merged
    assert "word for word the baseline run's answer" in merged


def test_the_paired_difference_has_a_repeatable_interval() -> None:
    from app.evals.report import metrics_for, paired_difference

    rows = []
    for i, (auto, fused) in enumerate([(1.0, 1.0), (0.0, 1.0), (1.0, 0.0), (1.0, 1.0)]):
        rows += [
            _graded(f"q{i}", "fact", "auto", "fused", auto),
            _graded(f"q{i}", "fact", "fused", "fused", fused),
        ]
    run = EvalRun(meta=_meta(["auto", "fused"]), rows=rows)
    coverage = next(m for m in metrics_for(run) if m.key == "coverage")
    first = paired_difference(run, coverage, "auto", "fused")
    assert first == paired_difference(run, coverage, "auto", "fused")
    assert first is not None and first[0] == 0.0 and first[1] < 0 < first[2]
    assert "Auto minus Fused: +0 points, 95% interval" in to_markdown(run)
