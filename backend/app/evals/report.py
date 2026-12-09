"""Turn an eval run into tables: per strategy and question type, plus the router."""

import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from app.evals.evalset import TYPES
from app.evals.metrics import mean, median
from app.evals.runner import EXPECTED, EvalRun, Row

LABELS = {
    "auto": "Auto (router)",
    "vector": "Vector",
    "graph_local": "Graph: local",
    "graph_global": "Graph: global",
    "fused": "Fused",
}
TYPE_LABELS = {"fact": "Fact", "multi_hop": "Multi-hop", "theme": "Theme"}


@dataclass(frozen=True, slots=True)
class Metric:
    key: str
    title: str
    value: Callable[[Row], float | None]
    percent: bool = True


def _recall(k: str) -> Callable[[Row], float | None]:
    return lambda row: row.recall.get(k)


def metrics_for(run: EvalRun) -> list[Metric]:
    found: list[Metric] = []
    for k in run.meta["ks"]:
        found.append(Metric(f"recall@{k}", f"Evidence recall@{k}", _recall(str(k))))
    found.append(Metric("mrr", "MRR", lambda r: r.rr, percent=False))
    if not run.meta["retrieval_only"] and any(r.coverage is not None for r in run.rows):
        found.append(Metric("faithfulness", "Faithfulness", lambda r: r.faithfulness))
        found.append(Metric("coverage", "Key-point coverage", lambda r: r.coverage))
    return found


def table(run: EvalRun, metric: Metric) -> dict[str, dict[str, float | None]]:
    """strategy -> question type (and "all") -> mean of the metric over answered rows."""
    out: dict[str, dict[str, float | None]] = {}
    for strategy in run.meta["strategies"]:
        rows = [r for r in run.rows if r.strategy == strategy and not r.error]
        cells: dict[str, float | None] = {
            t: mean(metric.value(r) for r in rows if r.type == t) for t in TYPES
        }
        cells["all"] = mean(metric.value(r) for r in rows)
        out[strategy] = cells
    return out


def _fmt(value: float | None, percent: bool) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.0f}%" if percent else f"{value:.2f}"


def _best(cells: dict[str, dict[str, float | None]], column: str) -> set[str]:
    values = {s: c[column] for s, c in cells.items() if c[column] is not None}
    if not values:
        return set()
    top = max(v for v in values.values() if v is not None)
    return {s for s, v in values.items() if v == top}


def markdown_table(run: EvalRun, metric: Metric) -> str:
    cells = table(run, metric)
    columns = [*TYPES, "all"]
    best = {c: _best(cells, c) for c in columns}
    lines = [
        "| Strategy | " + " | ".join(TYPE_LABELS.get(c, "All") for c in columns) + " |",
        "| --- | " + " | ".join("---:" for _ in columns) + " |",
    ]
    for strategy, row in cells.items():
        values = []
        for c in columns:
            text = _fmt(row[c], metric.percent)
            values.append(f"**{text}**" if strategy in best[c] and len(cells) > 1 else text)
        label = LABELS.get(strategy, strategy)
        if strategy == "auto" and run.meta.get("router_only"):
            label = "Auto (projected)"
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    return "\n".join(lines)


def router_summary(rows: Sequence[Row]) -> dict[str, Any]:
    auto = [r for r in rows if r.strategy == "auto" and not r.error]
    if not auto:
        return {}
    hits = [r for r in auto if r.mode == EXPECTED[r.type].value]
    confusion = Counter((r.type, r.mode) for r in auto)
    methods = Counter(r.route_method or "?" for r in auto)
    typed = [r for r in auto if r.route_type is not None]
    return {
        "accuracy": len(hits) / len(auto),
        "count": len(auto),
        # Classified as the labelled type; "mixed" (fused) is a hedge, not a hit.
        "type_accuracy": (
            sum(r.route_type == r.type for r in typed) / len(typed) if typed else None
        ),
        "hedged": sum(r.route_type == "mixed" for r in typed) / len(typed) if typed else None,
        "to_vector": sum(r.mode == "vector" and r.type != "fact" for r in auto),
        "confusion": {f"{t}->{m}": n for (t, m), n in sorted(confusion.items())},
        "methods": dict(methods),
    }


def repeatability(run: EvalRun, metric: Metric) -> dict[str, Any]:
    """Auto next to the fixed strategy it routed to, on the same question and run. Both
    used the same passages, so any difference comes from sampling or the judge. Also
    Auto scored with that strategy's answers: the routing's effect without that noise."""
    by_key = {(r.question_id, r.strategy): r for r in run.rows if not r.error}
    pairs = [
        (auto, by_key[(auto.question_id, auto.mode)])
        for auto in run.rows
        if auto.strategy == "auto"
        and not auto.error
        and not auto.projected
        and (auto.question_id, auto.mode) in by_key
    ]
    if not pairs:
        return {}
    return {
        "pairs": len(pairs),
        "same_answer": sum(a.answer.strip() == b.answer.strip() for a, b in pairs),
        "same_score": sum(metric.value(a) == metric.value(b) for a, b in pairs),
        "routed": mean(metric.value(b) for _, b in pairs),
    }


def paired_difference(
    run: EvalRun, metric: Metric, a: str, b: str, *, resamples: int = 2000
) -> tuple[float, float, float] | None:
    """Mean of (a - b) over the questions both answered, with a 95% bootstrap interval
    over questions (seeded, so the report is repeatable). With 24 questions the interval
    is wide: it says how much the question sample alone could move the difference."""
    scores: dict[str, dict[str, float]] = {}
    for r in run.rows:
        value = metric.value(r)
        if not r.error and value is not None and r.strategy in (a, b):
            scores.setdefault(r.question_id, {})[r.strategy] = value
    diffs = [s[a] - s[b] for s in scores.values() if a in s and b in s]
    if len(diffs) < 2:
        return None
    rng = random.Random(0)
    means = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(resamples))
    return sum(diffs) / len(diffs), means[int(0.025 * resamples)], means[int(0.975 * resamples)]


def oracle_gap(run: EvalRun, metric: Metric) -> dict[str, float | None]:
    """Auto's score next to the best single strategy chosen per question (the oracle)."""
    fixed = [s for s in run.meta["strategies"] if s != "auto"]
    if "auto" not in run.meta["strategies"] or not fixed:
        return {}
    by_question: dict[str, dict[str, float | None]] = {}
    for r in run.rows:
        if not r.error:
            by_question.setdefault(r.question_id, {})[r.strategy] = metric.value(r)
    auto, oracle, best_single = [], [], {s: [] for s in fixed}  # type: ignore[var-annotated]
    for scores in by_question.values():
        if scores.get("auto") is not None:
            auto.append(scores["auto"])
        present = [scores[s] for s in fixed if scores.get(s) is not None]
        if present:
            oracle.append(max(present))  # type: ignore[type-var]
        for s in fixed:
            best_single[s].append(scores.get(s))
    singles = {s: mean(v) for s, v in best_single.items()}
    best = max((v for v in singles.values() if v is not None), default=None)
    return {"auto": mean(auto), "oracle": mean(oracle), "best_single": best}


def to_markdown(run: EvalRun) -> str:
    meta = run.meta
    router_only = bool(meta.get("router_only"))
    projected = any(r.projected for r in run.rows)
    metrics = metrics_for(run) if not router_only or projected else []
    answer_model = meta["chat"] or (
        f"none (router only, router model {meta.get('router_model')})"
        if router_only
        else "none (retrieval only)"
    )
    parts = [
        f"# Lumen eval: {meta['eval_set']}",
        "",
        f"- Document: `{meta['document']}` ({meta['chunk_count']} {meta['chunks']} chunks, "
        f"top {meta['top_k']} passages per answer)",
        f"- Answer model: {answer_model}",
        f"- Embeddings: {meta['embedder']} · reranker: {meta['reranker'] or 'none'} · "
        f"router: {meta['router']}",
        f"- Judge: {meta['judge'] or 'none'}"
        + (
            f" · answer sampling: {meta['sampling']}"
            if meta.get("sampling") and meta["chat"]
            else ""
        )
        + (f" · context window: {meta['num_ctx']:,} tokens" if meta.get("num_ctx") else ""),
        f"- Run: {meta['date']}, {len(run.rows)} "
        f"{'rows' if meta.get('baseline') or router_only else 'answers'} "
        f"({sum(1 for r in run.rows if r.error)} failed)",
    ]
    baseline = meta.get("baseline")
    if baseline:
        names = ", ".join(LABELS.get(s, s) for s in baseline["strategies"])
        parts.append(
            f"- {names}: from the earlier run in `{baseline['path']}` ({baseline['date']}, "
            f"answer model {baseline['chat']}, {baseline.get('sampling', 'sampling unknown')}),"
            " not re-run."
        )
        if meta["chat"] and baseline.get("sampling") != meta.get("sampling"):
            parts.append(
                "- Answers here were sampled differently from the baseline's, so faithfulness "
                "and coverage are not directly comparable between the two. Retrieval scores "
                "are."
            )
    if router_only:
        parts.append(
            "- Router only: no new answers. "
            + (
                "Auto's scores are projected: each question takes the baseline's scores for "
                "the strategy the router picked."
                if projected
                else "Only the routing is scored."
            )
        )
    if metrics:
        parts += [
            "",
            "Bold marks the best strategy in each column. Evidence recall is the share of the "
            "exact evidence phrases found in the passages given to the model; MRR uses the "
            "first passage holding any of them.",
        ]
    if any(m.key == "coverage" for m in metrics):
        parts.append(
            "Faithfulness is the share of the answer's claims the passages support; coverage "
            "is the share of the question's key points the answer makes (both graded by the "
            "judge model)."
        )
    for metric in metrics:
        parts += ["", f"## {metric.title}", "", markdown_table(run, metric)]

    rows = [r for r in run.rows if not r.error]
    if router_only and not projected:
        rows = []
    lat = {s: median(r.latency_ms for r in rows if r.strategy == s) for s in meta["strategies"]}
    tokens = {
        s: median(r.input_tokens for r in rows if r.strategy == s) for s in meta["strategies"]
    }
    cost: list[str] = [
        "",
        "## Cost",
        "",
        "| Strategy | Median latency | Median input tokens |",
        "| --- | ---: | ---: |",
    ]
    for s in meta["strategies"]:
        value = lat[s]
        if value is None:
            latency = "n/a"
        elif value < 1000:
            latency = f"{value:.0f} ms"
        else:
            latency = f"{value / 1000:.1f} s"
        tok = f"{tokens[s]:,.0f}" if tokens[s] and not meta["retrieval_only"] else "n/a"
        cost.append(f"| {LABELS.get(s, s)} | {latency} | {tok} |")
    if rows:
        parts += cost

    router = router_summary(run.rows)
    if router:
        parts += [
            "",
            "## Router",
            "",
            f"The router sent {router['accuracy'] * 100:.0f}% of {router['count']} questions to "
            "the strategy expected for their type (fact: vector, multi-hop: graph local, "
            "theme: graph global). Decided by: "
            + ", ".join(f"{m} {n}" for m, n in router["methods"].items())
            + ".",
        ]
        if router["type_accuracy"] is not None:
            parts += [
                "",
                f"It classified {router['type_accuracy'] * 100:.0f}% as their labelled type, "
                f"hedged {router['hedged'] * 100:.0f}% as mixed (fused), and sent "
                f"{router['to_vector']} multi-hop or theme questions to vector search.",
            ]
        parts += [
            "",
            "| Question type | Routed to | Questions |",
            "| --- | --- | ---: |",
        ]
        for key, n in router["confusion"].items():
            kind, mode = key.split("->")
            parts.append(f"| {TYPE_LABELS[kind]} | {LABELS.get(mode, mode)} | {n} |")
        headline = metrics[-1] if metrics else None
        gap = oracle_gap(run, headline) if headline else {}
        if headline and gap.get("auto") is not None:
            parts += [
                "",
                f"{headline.title}: Auto {_fmt(gap['auto'], headline.percent)}, best single "
                f"strategy {_fmt(gap['best_single'], headline.percent)}, oracle (best strategy "
                f"per question) {_fmt(gap['oracle'], headline.percent)}.",
            ]
            singles = table(run, headline)
            best_name = max(
                (st for st in run.meta["strategies"] if st != "auto"),
                key=lambda st: singles[st]["all"] or -1.0,
                default=None,
            )
            diff = paired_difference(run, headline, "auto", best_name) if best_name else None
            if diff and best_name:
                scale = 100 if headline.percent else 1
                unit = " points" if headline.percent else ""
                mean_d, low, high = (v * scale for v in diff)
                parts += [
                    "",
                    f"Auto minus {LABELS.get(best_name, best_name)}: {mean_d:+.0f}{unit}, 95% "
                    f"interval {low:+.0f} to {high:+.0f} over questions. An interval that "
                    "includes 0 means this eval cannot tell the two apart.",
                ]
            same = repeatability(run, headline)
            if same:
                where = "the baseline run's answer" if baseline else "the answer"
                parts += [
                    "",
                    f"Repeatability: on {same['same_answer']} of {same['pairs']} questions "
                    f"Auto's answer was word for word {where} of the strategy it routed to, "
                    f"and the {headline.title.lower()} matched on {same['same_score']}. "
                    "Scored with those strategies' answers instead, Auto's routes reach "
                    f"{_fmt(same['routed'], headline.percent)}.",
                ]

    failures = [r for r in run.rows if r.error]
    if failures:
        parts += ["", "## Failures", ""]
        parts += [f"- {r.question_id} {r.strategy}: {r.error}" for r in failures]
    return "\n".join(parts) + "\n"


def check(run: EvalRun, thresholds: dict[str, Any]) -> list[str]:
    """Failures against minimums like {"vector": {"fact": {"recall@3": 0.8}}}."""
    by_key = {m.key: m for m in metrics_for(run)}
    problems: list[str] = []
    for strategy, per_type in thresholds.items():
        for kind, minimums in per_type.items():
            for key, minimum in minimums.items():
                metric = by_key.get(key)
                if metric is None or strategy not in run.meta["strategies"]:
                    problems.append(f"{strategy}/{kind}/{key}: not measured in this run")
                    continue
                value = table(run, metric)[strategy].get(kind)
                if value is None or value < float(minimum):
                    shown = "n/a" if value is None else f"{value:.3f}"
                    problems.append(f"{strategy}/{kind}/{key}: {shown} < {minimum}")
    return problems
