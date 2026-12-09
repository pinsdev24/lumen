"""The router: rule signals, rule classification, the model path and its fallbacks."""

from typing import Any

import pytest

from app.db.models import AnswerMode
from app.providers.base import ChatError
from app.router.router import classify_by_rules, route, signals_for
from tests.fakes import FakeChat

ENTITIES = ["Harbor Light Cooperative", "Harbor Light", "Ana Ruiz", "River survey", "AI"]


def test_signals_find_named_entities_longest_first() -> None:
    signals = signals_for("How did the Harbor Light Cooperative work with Ana Ruiz?", ENTITIES)
    assert signals.entities == ["Harbor Light Cooperative", "Ana Ruiz"]
    assert "with" not in signals.multi_hop_terms
    # Too-short names never match inside words.
    assert signals_for("Explain the main idea", ["AI"]).entities == []


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What year was the cooperative founded?", "fact"),
        ("How much did phase two cost?", "fact"),
        ("What are the main themes of the report?", "theme"),
        ("Summarize this document.", "theme"),
        ("How is the river survey related to Ana Ruiz?", "multi_hop"),
        ("What did Ana Ruiz and the Harbor Light Cooperative agree?", "multi_hop"),
        ("What themes come up around Ana Ruiz?", "mixed"),
        ("How do these programmes influence each other?", "mixed"),
    ],
)
def test_rules_classify_question_shapes(question: str, expected: str) -> None:
    kind, reason = classify_by_rules(signals_for(question, ENTITIES))
    assert kind == expected
    assert reason


async def test_auto_uses_the_model_and_records_its_reason() -> None:
    def reply(system: str, user: str) -> dict[str, Any]:
        assert "graph entities named: Ana Ruiz" in user
        return {"type": "multi_hop", "reason": "Links a person to a project."}

    chat = FakeChat("", json_reply=reply)
    decision = await route(
        "Which project did Ana Ruiz start?",
        requested=AnswerMode.AUTO,
        graph_ready=True,
        entity_names=ENTITIES,
        chat=chat,
    )
    assert decision.mode is AnswerMode.GRAPH_LOCAL
    assert decision.method == "model"
    assert decision.question_type == "multi_hop"
    assert decision.reason == "Links a person to a project."
    assert decision.as_dict()["mode"] == "graph_local"


@pytest.mark.parametrize(
    "reply",
    [
        lambda s, u: {"type": "poetry", "reason": "?"},
        lambda s, u: (_ for _ in ()).throw(ChatError("model offline")),
    ],
)
async def test_a_failing_router_model_falls_back_to_the_rules(reply: Any) -> None:
    decision = await route(
        "What are the main themes?",
        requested=AnswerMode.AUTO,
        graph_ready=True,
        entity_names=[],
        chat=FakeChat("", json_reply=reply),
    )
    assert decision.method == "rules"
    assert decision.mode is AnswerMode.GRAPH_GLOBAL
    assert decision.error and decision.error.startswith("Router model failed")


async def test_without_a_graph_auto_answers_with_vector_search_and_no_model_call() -> None:
    chat = FakeChat("", json_reply=lambda s, u: {"type": "theme", "reason": "x"})
    decision = await route(
        "What are the main themes?",
        requested=AnswerMode.AUTO,
        graph_ready=False,
        entity_names=[],
        chat=chat,
    )
    assert decision.mode is AnswerMode.VECTOR
    assert decision.downgraded
    assert decision.question_type == "theme"
    assert "not ready" in decision.reason
    assert chat.json_prompts == []


async def test_an_explicit_mode_is_kept() -> None:
    decision = await route(
        "What are the main themes?",
        requested=AnswerMode.VECTOR,
        graph_ready=True,
        entity_names=[],
        chat=None,
        method="rules",
    )
    assert decision.mode is AnswerMode.VECTOR
    assert decision.method == "user"
    assert decision.question_type is None


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # Two parts joined by "and": each needs its own facts.
        ("Which school runs the club, and what else does it do with us?", "multi_hop"),
        # Theme wording beyond "main themes".
        ("What does the report say about accessibility?", "theme"),
        ("What were the biggest challenges this year?", "theme"),
        ("How did the budget cut shape the year?", "theme"),
        # No wording settles it: hedge to fused, not vector.
        ("How is the organisation using data?", "mixed"),
        ("Tell me about the merger.", "mixed"),
    ],
)
def test_rules_recognise_two_part_and_broad_questions(question: str, expected: str) -> None:
    kind, _ = classify_by_rules(signals_for(question, ENTITIES))
    assert kind == expected


@pytest.mark.parametrize(
    ("question", "model_says", "expected_mode"),
    [
        # The rules contradict "fact": hedge to fused.
        ("Which college built it, and what else does it do?", "fact", AnswerMode.FUSED),
        ("What did Ana Ruiz agree with the river survey team?", "fact", AnswerMode.FUSED),
        ("What does the report say about safety?", "fact", AnswerMode.FUSED),
        ("What themes link Ana Ruiz and the Harbor Light Cooperative?", "theme", AnswerMode.FUSED),
        # Nothing contradicts the model.
        ("How much did phase two cost?", "fact", AnswerMode.VECTOR),
        ("What are the main risks?", "theme", AnswerMode.GRAPH_GLOBAL),
        ("How is the river survey funded?", "multi_hop", AnswerMode.GRAPH_LOCAL),
    ],
)
async def test_a_contradicted_model_answer_is_hedged_to_fused(
    question: str, model_says: str, expected_mode: AnswerMode
) -> None:
    chat = FakeChat("", json_reply=lambda s, u: {"type": model_says, "reason": "Model reason."})
    decision = await route(
        question,
        requested=AnswerMode.AUTO,
        graph_ready=True,
        entity_names=ENTITIES,
        chat=chat,
    )
    assert decision.mode is expected_mode
    assert decision.method == "model"
    assert decision.reason.startswith("Model reason.")
    if expected_mode is AnswerMode.FUSED:
        assert decision.question_type == "mixed"
        assert "fused" in decision.reason
