"""Community detection with Leiden, and the LLM report written for each community.

Leiden (Traag et al., 2019) refines Louvain so every community is internally connected.
networkx (BSD) runs it natively and returns one partition per aggregation level, from
fine to coarse. Lumen keeps two levels: fine communities (level 0) answer local
questions about a topic; coarse ones (level 1) are what global search reads.
"""

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from app.graph.resolution import Entity, Relation
from app.providers.base import ChatMessage, ChatModel, Usage

SEED = 42


@dataclass(slots=True)
class Community:
    """A group of closely connected entities at one level, with its report once written."""

    id: uuid.UUID
    level: int
    entity_ids: list[uuid.UUID]
    parent_id: uuid.UUID | None = None
    title: str = ""
    summary: str = ""
    findings: list[dict[str, str]] = field(default_factory=list)
    rating: float = 0.0
    weight: float = 0.0  # sum of internal relation weights, used to rank communities


@dataclass(slots=True)
class CommunityResult:
    """Every community, the modularity of the coarsest partition, and the number of levels."""

    communities: list[Community]
    modularity: float
    levels: int


def build_graph(entities: list[Entity], relations: list[Relation]) -> nx.Graph:
    """An undirected networkx graph of the entities, with relation weights summed per pair."""
    graph = nx.Graph()
    for entity in entities:
        graph.add_node(entity.id)
    for relation in relations:
        graph.add_edge(relation.source_id, relation.target_id, weight=relation.weight)
    return graph


def detect(
    document_id: uuid.UUID, entities: list[Entity], relations: list[Relation]
) -> CommunityResult:
    """Partition the entity graph with Leiden and keep up to two levels.

    Ids are derived from the document and position, so a rebuild gives stable ids. Each
    fine community points to the coarse community that holds most of its entities."""
    graph = build_graph(entities, relations)
    if graph.number_of_nodes() == 0:
        return CommunityResult([], 0.0, 0)
    if graph.number_of_edges() == 0:
        partitions = [[{n} for n in graph.nodes]]
    else:
        partitions = [
            [set(c) for c in p]
            for p in nx.community.leiden_partitions(
                graph, weight="weight", metric="modularity", seed=SEED
            )
        ]
    fine = partitions[0]
    coarse = partitions[-1]
    levels = [fine] if len(coarse) == len(fine) else [fine, coarse]

    def weight_of(nodes: set[Any]) -> float:
        return float(graph.subgraph(nodes).size(weight="weight"))

    communities: list[Community] = []
    by_level: list[list[Community]] = []
    for level, partition in enumerate(levels):
        ordered = sorted(partition, key=lambda c: (-len(c), sorted(map(str, c))[0]))
        made = [
            Community(
                id=uuid.uuid5(document_id, f"community:{level}:{index}"),
                level=level,
                entity_ids=sorted(nodes, key=str),
                weight=weight_of(nodes),
            )
            for index, nodes in enumerate(ordered)
        ]
        by_level.append(made)
        communities.extend(made)

    if len(by_level) == 2:
        owner = {node: c.id for c in by_level[1] for node in c.entity_ids}
        for child in by_level[0]:
            votes = Counter(owner[n] for n in child.entity_ids)
            child.parent_id = votes.most_common(1)[0][0]

    modularity = nx.community.modularity(graph, levels[-1], weight="weight")
    return CommunityResult(communities, round(float(modularity), 4), len(levels))


REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "explanation": {"type": "string"},
                },
                "required": ["summary", "explanation"],
                "additionalProperties": False,
            },
        },
        "rating": {"type": "number"},
    },
    "required": ["title", "summary", "findings", "rating"],
    "additionalProperties": False,
}

REPORT_SYSTEM_PROMPT = """\
You write a short report about one community of a knowledge graph built from a document:
a group of entities that are closely connected to each other.

Return:
- title: 2 to 6 words naming what ties the community together;
- summary: 2 to 4 sentences on what the community is about and how its main entities relate;
- findings: up to 5 key points, each with a one-line summary and a 1 to 2 sentence explanation;
- rating: how central this community is to the document, from 0 (peripheral) to 10 (core topic).

Use only the entities and relations given."""

MAX_REPORT_ENTITIES = 40
MAX_REPORT_RELATIONS = 60


def report_prompt(
    community: Community, entities: dict[uuid.UUID, Entity], relations: list[Relation]
) -> str:
    """The community's best-known entities and strongest internal relations, as prompt text."""
    members = set(community.entity_ids)
    ranked = sorted(
        (entities[i] for i in community.entity_ids), key=lambda e: (-e.mentions, e.name)
    )[:MAX_REPORT_ENTITIES]
    inner = sorted(
        (r for r in relations if r.source_id in members and r.target_id in members),
        key=lambda r: -r.weight,
    )[:MAX_REPORT_RELATIONS]
    entity_lines = "\n".join(f"- {e.name} ({e.type}): {e.description}" for e in ranked)
    relation_lines = "\n".join(
        f"- {entities[r.source_id].name} -> {entities[r.target_id].name}: {r.description}"
        for r in inner
    )
    return f"Entities:\n{entity_lines}\n\nRelations:\n{relation_lines or '- (none)'}"


async def write_report(
    chat: ChatModel,
    community: Community,
    entities: dict[uuid.UUID, Entity],
    relations: list[Relation],
    *,
    max_tokens: int = 2048,
) -> Usage:
    """Ask the model for the community's title, summary, findings and rating, and store
    them on the community."""
    data, usage = await chat.complete_json(
        REPORT_SYSTEM_PROMPT,
        [ChatMessage(role="user", content=report_prompt(community, entities, relations))],
        REPORT_SCHEMA,
        max_tokens=max_tokens,
    )
    community.title = str(data.get("title", "")).strip()[:120]
    community.summary = str(data.get("summary", "")).strip()
    community.findings = [
        {"summary": str(f.get("summary", "")), "explanation": str(f.get("explanation", ""))}
        for f in (data.get("findings") or [])[:5]
        if isinstance(f, dict)
    ]
    try:
        community.rating = min(max(float(data.get("rating", 0)), 0.0), 10.0)
    except (TypeError, ValueError):
        community.rating = 0.0
    return usage


def name_without_report(community: Community, entities: dict[uuid.UUID, Entity]) -> None:
    """Communities too small to summarise are named after their main entity."""
    main = max((entities[i] for i in community.entity_ids), key=lambda e: e.mentions)
    community.title = main.name
    community.summary = main.description
