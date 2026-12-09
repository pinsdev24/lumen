"""The router: decide per question between vector RAG, graph local, graph global or both.

Han et al. (2025, "RAG vs. GraphRAG: A Systematic Evaluation") find that vector RAG wins
on specific, single-hop questions, graph local search on questions that connect several
named things, and community-summary search on questions about a whole corpus, and that
selecting a strategy per question beats either one alone. The router follows that split:

    fact      -> VECTOR        a specific detail, figure or passage
    multi_hop -> GRAPH_LOCAL   how two or more named things connect
    theme     -> GRAPH_GLOBAL  themes, summaries, the document as a whole
    mixed     -> FUSED         unclear or several of the above: both, fused

Two classifiers produce the type. Rules are free and instant: patterns in the wording,
plus how many of the document's graph entities the question names. The model
classifier (one small structured-output call) reads the question and the rule signals
and decides, and falls back to the rules if it fails. Either way the decision, its
reason and the signals are stored with the question, so the UI can show why.
"""

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from app.db.models import AnswerMode
from app.graph.extraction import normalize_name
from app.providers.base import ChatError, ChatMessage, ChatModel

QuestionType = Literal["fact", "multi_hop", "theme", "mixed"]
QUESTION_TYPES: tuple[QuestionType, ...] = ("fact", "multi_hop", "theme", "mixed")

STRATEGY: dict[str, AnswerMode] = {
    "fact": AnswerMode.VECTOR,
    "multi_hop": AnswerMode.GRAPH_LOCAL,
    "theme": AnswerMode.GRAPH_GLOBAL,
    "mixed": AnswerMode.FUSED,
}

_THEME = re.compile(
    r"\b(main|key|major|central|common|recurring|overall|underlying)\s+"
    r"(themes?|topics?|ideas?|points?|arguments?|messages?|takeaways?|findings?|lessons?)\b"
    r"|\bsummar(y|ise|ize|ising|izing)\b|\boverview\b|\bas a whole\b|\boverall\b"
    r"|\bwhat\s+(is|are)\s+(this|the)\s+(document|paper|report|book|text|handbook)\s+about\b"
    r"|\bacross\s+the\s+(whole\s+)?(document|paper|report|book|text)\b"
    r"|\b(themes?|trends?|patterns?)\b",
    re.IGNORECASE,
)
_MULTI_HOP = re.compile(
    r"\b(relat\w*|connect\w*|link\w*|between|interact\w*|depend\w*|affect\w*|"
    r"influenc\w*|impact\w*|lead\w*\s+to|caus\w*|contribut\w*|compar\w*|differ\w*|"
    r"both|together|through|via|whose|who\s+(funded|founded|leads?|led|works?|worked))\b",
    re.IGNORECASE,
)
_FACT = re.compile(
    r"^\s*(what|which|when|where|who|how\s+(many|much|long|old|often))\b"
    r"|\b(date|year|number|percent|percentage|amount|figure|name|define|definition)\b",
    re.IGNORECASE,
)

ROUTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(QUESTION_TYPES)},
        "reason": {"type": "string"},
    },
    "required": ["type", "reason"],
}

ROUTER_SYSTEM_PROMPT = """\
You route questions about one document to a retrieval strategy. Classify the question:

- fact: asks for a specific detail, figure, definition, date or passage.
  "What year was the cooperative founded?" "How much did phase two cost?"
- multi_hop: asks how two or more named things are connected, or needs facts about one
  thing to answer about another. "How is the river survey related to the new
  ferry route?" "Who funded the project that Ana Ruiz started?"
- theme: asks about themes, trends, a summary or the document as a whole.
  "What are the main challenges the report describes?" "Summarise the document."
- mixed: clearly needs both a specific detail and the wider picture, or you cannot tell.

You also get signals from simple rules (wording patterns and how many entities from the
document's knowledge graph the question names). Use them as hints, not as the answer.
Reply with the type and one short sentence of reason, in JSON."""


@dataclass(slots=True)
class Signals:
    theme_terms: list[str] = field(default_factory=list)
    multi_hop_terms: list[str] = field(default_factory=list)
    fact_terms: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Route:
    """Why a question was answered the way it was."""

    requested: str  # the mode asked for: "auto", or an explicit mode
    mode: AnswerMode  # the mode actually used
    question_type: QuestionType | None
    method: Literal["model", "rules", "user"]
    reason: str
    signals: Signals
    error: str | None = None
    downgraded: bool = False  # a graph mode was picked but the graph is not ready
    ms: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["mode"] = self.mode.value
        return data


def _terms(pattern: re.Pattern[str], text: str) -> list[str]:
    found: list[str] = []
    for match in pattern.finditer(text):
        term = match.group(0).strip().lower()
        if term not in found:
            found.append(term)
    return found


def signals_for(question: str, entity_names: list[str]) -> Signals:
    """Wording patterns, and the graph entities the question names, in question order.
    Longer names match first, so "Harbor Light Cooperative" is counted once, not again
    as "Harbor Light"."""
    normalized = f" {normalize_name(question)} "
    found: list[tuple[int, str]] = []
    taken = normalized
    for name in sorted({n for n in entity_names if n.strip()}, key=len, reverse=True):
        key = normalize_name(name)
        if len(key) < 3:
            continue
        needle = f" {key} "
        at = taken.find(needle)
        if at >= 0:
            found.append((at, name))
            # Blank it out (same length, so later positions still compare).
            taken = taken.replace(needle, " " + "#" * len(key) + " ")
    named = [name for _, name in sorted(found)]
    return Signals(
        theme_terms=_terms(_THEME, question),
        multi_hop_terms=_terms(_MULTI_HOP, question),
        fact_terms=_terms(_FACT, question),
        entities=named,
    )


def classify_by_rules(signals: Signals) -> tuple[QuestionType, str]:
    if signals.theme_terms and not signals.entities:
        return "theme", f"Asks about the document as a whole ({signals.theme_terms[0]!r})."
    if len(signals.entities) >= 2 or (signals.entities and signals.multi_hop_terms):
        names = ", ".join(signals.entities[:3])
        return "multi_hop", f"Connects named things from the graph ({names})."
    if signals.theme_terms:
        return "mixed", "Asks about themes around a specific entity: both strategies, fused."
    if signals.multi_hop_terms and not signals.fact_terms:
        return (
            "mixed",
            f"Asks about connections ({signals.multi_hop_terms[0]!r}) without naming them.",
        )
    return "fact", "Asks for a specific detail: vector search finds the passage."


def _signals_text(signals: Signals) -> str:
    parts = [
        f"theme wording: {', '.join(signals.theme_terms) or 'none'}",
        f"connection wording: {', '.join(signals.multi_hop_terms) or 'none'}",
        f"fact wording: {', '.join(signals.fact_terms) or 'none'}",
        f"graph entities named: {', '.join(signals.entities) or 'none'}",
    ]
    return "; ".join(parts)


async def classify_with_model(
    chat: ChatModel, question: str, signals: Signals, *, max_tokens: int = 256
) -> tuple[QuestionType, str]:
    reply, _ = await chat.complete_json(
        ROUTER_SYSTEM_PROMPT,
        [ChatMessage("user", f"Question: {question}\nSignals: {_signals_text(signals)}")],
        ROUTER_SCHEMA,
        max_tokens=max_tokens,
    )
    kind = str(reply.get("type", "")).strip().lower()
    if kind not in QUESTION_TYPES:
        raise ChatError(f"The router model answered an unknown type {kind!r}.")
    reason = str(reply.get("reason", "")).strip() or "No reason given."
    return kind, reason


async def route(
    question: str,
    *,
    requested: AnswerMode,
    graph_ready: bool,
    entity_names: list[str],
    chat: ChatModel | None,
    method: Literal["model", "rules"] = "model",
) -> Route:
    """Decide the mode for one question. An explicit mode is kept as asked (the reader
    overrides the router); AUTO is classified. A graph mode without a ready graph falls
    back to vector search, and the route says so."""
    start = time.perf_counter()
    signals = signals_for(question, entity_names)
    if requested is not AnswerMode.AUTO:
        decision = Route(
            requested=requested.value,
            mode=requested,
            question_type=None,
            method="user",
            reason="Chosen by the reader.",
            signals=signals,
        )
    else:
        error: str | None = None
        used: Literal["model", "rules"] = "rules"
        kind, reason = classify_by_rules(signals)
        # Without a graph every choice ends in vector search: no model call needed.
        if method == "model" and chat is not None and graph_ready:
            try:
                kind, reason = await classify_with_model(chat, question, signals)
                used = "model"
            except Exception as exc:  # routing must never fail the answer
                detail = str(exc) if isinstance(exc, ChatError) else type(exc).__name__
                error = f"Router model failed, used the rules: {detail}"
        decision = Route(
            requested=AnswerMode.AUTO.value,
            mode=STRATEGY[kind],
            question_type=kind,
            method=used,
            reason=reason,
            signals=signals,
            error=error,
        )
    if decision.mode is not AnswerMode.VECTOR and not graph_ready:
        decision.mode = AnswerMode.VECTOR
        decision.downgraded = True
        decision.reason += " The knowledge graph is not ready, so vector search answers."
    decision.ms = round((time.perf_counter() - start) * 1000, 2)
    return decision
