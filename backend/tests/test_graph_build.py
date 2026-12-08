"""Extraction parsing, entity resolution and community detection (no services)."""

import uuid

import pytest

from app.graph.communities import detect, name_without_report, report_prompt, write_report
from app.graph.extraction import ChunkExtraction, normalize_name, parse_extraction
from app.graph.resolution import resolve
from tests.fakes import FakeChat, FakeEmbedder

DOC = uuid.UUID("00000000-0000-0000-0000-000000000001")
C1, C2, C3 = (uuid.UUID(int=i) for i in (11, 12, 13))


def extraction(chunk: uuid.UUID, entities: list[tuple[str, str]], relations=()) -> ChunkExtraction:  # type: ignore[no-untyped-def]
    return parse_extraction(
        {
            "entities": [{"name": n, "type": t, "description": f"{n} desc"} for n, t in entities],
            "relations": [
                {"source": s, "target": t, "description": f"{s} to {t}", "strength": w}
                for s, t, w in relations
            ],
        },
        chunk,
    )


def test_names_are_normalised_for_matching() -> None:
    assert normalize_name("The U.S. Army") == "us army"
    assert normalize_name("  Café  Society ") == "cafe society"


def test_parsing_drops_unknown_endpoints_and_clamps_strength() -> None:
    result = parse_extraction(
        {
            "entities": [
                {"name": "Neo4j", "type": "technology", "description": "graph db"},
                {"name": "neo4j", "type": "technology", "description": "duplicate"},
                {"name": "Cypher", "type": "weird", "description": "query language"},
                {"name": "x", "type": "other", "description": "too short"},
            ],
            "relations": [
                {"source": "Neo4j", "target": "Cypher", "description": "uses", "strength": 42},
                {"source": "Neo4j", "target": "Postgres", "description": "?", "strength": 3},
                {"source": "Neo4j", "target": "neo4j", "description": "self", "strength": 3},
            ],
        },
        C1,
    )

    assert [(e.name, e.type) for e in result.entities] == [
        ("Neo4j", "technology"),
        ("Cypher", "other"),
    ]
    assert [(r.source, r.target, r.strength) for r in result.relations] == [("Neo4j", "Cypher", 10)]
    assert result.dropped_relations == 2


async def test_resolution_merges_names_acronyms_and_spellings() -> None:
    extractions = [
        extraction(
            C1,
            [("Large Language Model", "technology"), ("OpenAI", "organization")],
            [("OpenAI", "Large Language Model", 8)],
        ),
        extraction(
            C2,
            [("LLM", "technology"), ("The OpenAI", "organization"), ("Leiden algorithm", "method")],
            [("LLM", "Leiden algorithm", 4)],
        ),
        extraction(C3, [("Leiden algorithms", "method"), ("Paris", "location")]),
    ]

    graph = await resolve(DOC, extractions, FakeEmbedder())

    names = {e.name: e for e in graph.entities}
    assert set(names) == {"Large Language Model", "OpenAI", "Leiden algorithm", "Paris"}
    llm = names["Large Language Model"]
    assert llm.aliases == ["LLM"]
    assert set(llm.chunk_ids) == {C1, C2}
    assert names["OpenAI"].mentions == 2
    reasons = {(m.merged, m.reason) for m in graph.merges}
    assert ("LLM", "acronym") in reasons
    assert ("Leiden algorithms", "similar name") in reasons
    assert ("The OpenAI", "same name") in reasons
    assert len(graph.relations) == 2
    assert all(len(e.embedding) == 768 for e in graph.entities)
    # Ids are stable across runs, so a reprocessed document keeps its entity ids.
    again = await resolve(DOC, extractions, FakeEmbedder())
    assert {e.id for e in again.entities} == {e.id for e in graph.entities}


async def test_relations_between_the_same_pair_are_aggregated() -> None:
    extractions = [
        extraction(C1, [("Alice", "person"), ("Bob", "person")], [("Alice", "Bob", 5)]),
        extraction(C2, [("Bob", "person"), ("Alice", "person")], [("Bob", "Alice", 3)]),
        extraction(C3, [("Alice", "person"), ("Bob", "person")], [("Alice", "Bob", 2)]),
    ]

    graph = await resolve(DOC, extractions, FakeEmbedder())

    [relation] = graph.relations
    assert relation.weight == 10
    assert set(relation.chunk_ids) == {C1, C2, C3}
    names = {e.id: e.name for e in graph.entities}
    assert (names[relation.source_id], names[relation.target_id]) == ("Alice", "Bob")


async def test_leiden_finds_the_two_clusters_and_nests_levels() -> None:
    a = [f"A{i}" for i in range(5)]
    b = [f"B{i}" for i in range(5)]
    relations = [(x, y, 9) for group in (a, b) for x in group for y in group if x < y]
    relations.append(("A0", "B0", 1))
    entities = [(n, "concept") for n in a + b]
    graph = await resolve(DOC, [extraction(C1, entities, relations)], FakeEmbedder())

    result = detect(DOC, graph.entities, graph.relations)

    level0 = [c for c in result.communities if c.level == 0]
    names = {e.id: e.name for e in graph.entities}
    clusters = sorted(sorted(names[i][0] for i in c.entity_ids) for c in level0)
    assert clusters == [["A"] * 5, ["B"] * 5]
    assert result.modularity > 0.3
    assert all(c.parent_id is None for c in level0) or result.levels == 2


async def test_a_graph_without_relations_gives_singleton_communities() -> None:
    graph = await resolve(
        DOC, [extraction(C1, [("Alpha", "concept"), ("Beta", "concept")])], FakeEmbedder()
    )
    result = detect(DOC, graph.entities, graph.relations)
    assert sorted(len(c.entity_ids) for c in result.communities) == [1, 1]


async def test_community_report_fields_are_validated() -> None:
    graph = await resolve(
        DOC,
        [extraction(C1, [("Alice", "person"), ("Bob", "person")], [("Alice", "Bob", 5)])],
        FakeEmbedder(),
    )
    [community] = detect(DOC, graph.entities, graph.relations).communities
    entities = {e.id: e for e in graph.entities}
    chat = FakeChat(
        json_reply=lambda system, user: {
            "title": "Alice and Bob",
            "summary": "Two colleagues.",
            "findings": [{"summary": "They work together", "explanation": "Stated."}] * 7,
            "rating": 14,
        }
    )

    await write_report(chat, community, entities, graph.relations)

    assert community.title == "Alice and Bob"
    assert len(community.findings) == 5
    assert community.rating == 10
    prompt = report_prompt(community, entities, graph.relations)
    assert "- Alice -> Bob: Alice to Bob" in prompt or "- Bob -> Alice" in prompt
    name_without_report(community, entities)
    assert community.title in {"Alice", "Bob"}


@pytest.mark.parametrize("text", ['```json\n{"a": 1}\n```', '{"a": 1}'])
def test_json_replies_tolerate_code_fences(text: str) -> None:
    from app.providers.base import parse_json_reply

    assert parse_json_reply(text) == {"a": 1}


async def test_numbered_names_are_never_merged() -> None:
    graph = await resolve(
        DOC,
        [
            extraction(
                C1, [("Section 1", "concept"), ("Section 2", "concept"), ("GPT-4", "product")]
            ),
            extraction(C2, [("GPT-3", "product")]),
        ],
        FakeEmbedder(),
    )
    assert len(graph.entities) == 4
