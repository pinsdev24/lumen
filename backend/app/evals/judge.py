"""Model-graded answer quality: faithfulness to the passages, coverage of key points.

Both use structured output, so the grade is parsed, not scraped from prose. A model
grading answers is biased (towards its own wording, and leniently on vague claims),
so the report names the judge and these scores sit next to the deterministic
retrieval metrics rather than replacing them.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.providers.base import ChatMessage, ChatModel, Usage

FAITHFULNESS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "supported": {"type": "boolean"},
                },
                "required": ["claim", "supported"],
            },
        }
    },
    "required": ["claims"],
}

FAITHFULNESS_PROMPT = """\
You check whether an answer is supported by the numbered passages it was written from.
List the answer's factual claims, one per item, in your own short words. Skip citation
markers, hedges, and statements that the passages do not mention something. For each
claim, decide whether the passages state or directly imply it. Reply in JSON."""

COVERAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "covered": {"type": "boolean"},
                },
                "required": ["n", "covered"],
            },
        }
    },
    "required": ["points"],
}

COVERAGE_PROMPT = """\
You compare an answer with numbered key points that a complete answer would make.
For each key point, decide whether the answer states it, in any wording. A point that
is only hinted at, or stated wrongly, is not covered. Reply in JSON with one item per
key point, using its number."""


@dataclass(slots=True)
class Grade:
    """The judge's verdict on one answer."""

    faithfulness: float | None  # supported claims / claims; None if no claims
    claims: list[dict[str, Any]]
    coverage: float | None  # covered key points / key points; None if none given
    usage: Usage


def _passages(passages: Sequence[str]) -> str:
    return "\n\n".join(f"[{i}] {p}" for i, p in enumerate(passages, start=1))


async def grade(
    judge: ChatModel,
    question: str,
    answer: str,
    passages: Sequence[str],
    key_points: Sequence[str],
    *,
    max_tokens: int = 1024,
) -> Grade:
    """Grade one answer with two judge calls: faithfulness (are its claims supported by
    the passages?) and coverage (which expected key points does it make?)."""
    usage = Usage(0, 0)
    faithful: float | None = None
    claims: list[dict[str, Any]] = []
    if answer.strip():
        reply, used = await judge.complete_json(
            FAITHFULNESS_PROMPT,
            [
                ChatMessage(
                    "user",
                    f"Passages:\n{_passages(passages)}\n\nQuestion: {question}\n\nAnswer: {answer}",
                )
            ],
            FAITHFULNESS_SCHEMA,
            max_tokens=max_tokens,
        )
        usage = Usage(
            usage.input_tokens + used.input_tokens, usage.output_tokens + used.output_tokens
        )
        claims = [c for c in reply.get("claims", []) if isinstance(c, dict)]
        if claims:
            faithful = sum(1 for c in claims if c.get("supported") is True) / len(claims)
    covered: float | None = None
    if key_points:
        numbered = "\n".join(f"{i}. {p}" for i, p in enumerate(key_points, start=1))
        reply, used = await judge.complete_json(
            COVERAGE_PROMPT,
            [ChatMessage("user", f"Key points:\n{numbered}\n\nAnswer: {answer}")],
            COVERAGE_SCHEMA,
            max_tokens=max_tokens,
        )
        usage = Usage(
            usage.input_tokens + used.input_tokens, usage.output_tokens + used.output_tokens
        )
        marks = {
            int(p["n"]): p.get("covered") is True
            for p in reply.get("points", [])
            if isinstance(p, dict) and isinstance(p.get("n"), int)
        }
        covered = sum(1 for i in range(1, len(key_points) + 1) if marks.get(i)) / len(key_points)
    return Grade(faithfulness=faithful, claims=claims, coverage=covered, usage=usage)
