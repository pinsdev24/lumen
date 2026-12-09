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


def test_evidence_phrases_are_quotes_from_the_sample_document() -> None:
    from app.evals.metrics import normalize
    from app.pipeline.chunking import fixed_chunks, structure_chunks
    from app.pipeline.parsing import parse_pdf

    eval_set = load_eval_set(SETS / "saltmarsh.yaml")
    parsed = parse_pdf(eval_set.document)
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
