"""Command line: run an eval set against the configured stack.

    python -m app.evals.run evals/sets/saltmarsh.yaml
    python -m app.evals.run evals/sets/saltmarsh.yaml --strategies vector --retrieval-only \\
        --check evals/thresholds.yaml

Needs Postgres, Redis and (for graph strategies) Neo4j and a chat model, configured
like the worker. Writes <out>/<set>.json (every answer and score) and <set>.md.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import yaml
from redis.asyncio import Redis

from app.db.models import AnswerMode, ChunkStrategy
from app.evals.evalset import load_eval_set
from app.evals.report import check, to_markdown
from app.evals.runner import EvalConfig, run_eval


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.evals.run", description=__doc__)
    parser.add_argument("eval_set", type=Path)
    parser.add_argument(
        "--strategies",
        default="auto,vector,graph_local,graph_global,fused",
        help="comma-separated: auto, vector, graph_local, graph_global, fused",
    )
    parser.add_argument("--k", default="3,6", help="recall cut-offs, e.g. 3,6")
    parser.add_argument("--chunks", default="structure", choices=["structure", "fixed"])
    parser.add_argument("--retrieval-only", action="store_true", help="skip generation")
    parser.add_argument("--no-judge", action="store_true", help="skip model grading")
    parser.add_argument("--rebuild", action="store_true", help="re-ingest the document")
    parser.add_argument("--out", type=Path, default=Path("evals/results"))
    parser.add_argument("--check", type=Path, help="thresholds YAML; exit 1 below them")
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> int:
    from app.workers.settings import answer_deps, shutdown, startup

    args = parse_args(argv)
    eval_set = load_eval_set(args.eval_set)
    strategies = [AnswerMode(s.strip()) for s in args.strategies.split(",") if s.strip()]
    config = EvalConfig(
        strategies=strategies,
        ks=tuple(sorted(int(k) for k in args.k.split(","))),
        judge=not args.no_judge,
        retrieval_only=args.retrieval_only,
        rebuild=args.rebuild,
        chunks=ChunkStrategy(args.chunks),
    )
    ctx: dict[str, Any] = {}
    await startup(ctx)
    ctx["redis"] = Redis.from_url(ctx["settings"].redis_url)
    try:
        if "reranker_warm_up" in ctx:
            await ctx["reranker_warm_up"]
        run = await run_eval(ctx, answer_deps(ctx), eval_set, config)
    finally:
        await ctx["redis"].aclose()
        await shutdown(ctx)

    args.out.mkdir(parents=True, exist_ok=True)
    suffix = "-retrieval" if config.retrieval_only else ""
    json_path = args.out / f"{eval_set.name}{suffix}.json"
    md_path = args.out / f"{eval_set.name}{suffix}.md"
    json_path.write_text(json.dumps(run.as_dict(), indent=2, ensure_ascii=False) + "\n")
    report = to_markdown(run)
    md_path.write_text(report)
    print("\n" + report)
    print(f"Wrote {json_path} and {md_path}")

    if args.check:
        problems = check(run, yaml.safe_load(args.check.read_text()) or {})
        if problems:
            print("Below the thresholds in " + str(args.check) + ":", *problems, sep="\n  ")
            return 1
        print(f"All thresholds in {args.check} met.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
