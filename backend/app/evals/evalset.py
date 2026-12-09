"""Eval sets: tagged questions with the evidence and key points a good answer needs."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

QuestionType = Literal["fact", "multi_hop", "theme"]
TYPES: tuple[QuestionType, ...] = ("fact", "multi_hop", "theme")


@dataclass(frozen=True, slots=True)
class EvalQuestion:
    """A question with its expected type, evidence phrases and key points."""

    id: str
    type: QuestionType
    question: str
    evidence: tuple[str, ...]
    key_points: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EvalSet:
    """A document and the questions asked about it."""

    name: str
    document: Path
    questions: tuple[EvalQuestion, ...]


class InvalidEvalSet(ValueError):
    """The YAML file does not describe a valid eval set."""

    pass


def load_eval_set(path: Path, *, require_evidence: bool = True) -> EvalSet:
    """Load and check a set. A router-only set (questions and types, no answers to
    score) passes require_evidence=False."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if "document" not in data or not data.get("questions"):
        raise InvalidEvalSet(f"{path}: needs a document and at least one question")
    questions: list[EvalQuestion] = []
    seen: set[str] = set()
    for raw in data["questions"]:
        qid = str(raw.get("id", "")).strip()
        kind = raw.get("type")
        if not qid or qid in seen:
            raise InvalidEvalSet(f"{path}: missing or duplicate question id {qid!r}")
        if kind not in TYPES:
            raise InvalidEvalSet(f"{path}: question {qid} has unknown type {kind!r}")
        evidence = tuple(str(e) for e in raw.get("evidence") or [])
        if not evidence and require_evidence:
            raise InvalidEvalSet(f"{path}: question {qid} needs evidence")
        seen.add(qid)
        questions.append(
            EvalQuestion(
                id=qid,
                type=kind,
                question=str(raw["question"]).strip(),
                evidence=evidence,
                key_points=tuple(str(k) for k in raw.get("key_points") or []),
            )
        )
    return EvalSet(
        name=path.stem,
        document=(path.parent / data["document"]).resolve(),
        questions=tuple(questions),
    )
