"""Entity resolution: turn per-chunk mentions into one node per real-world thing.

Mentions are grouped in three passes, each recorded so the UI can show why two names
became one entity:

1. same normalised name ("The OpenAI" and "openai");
2. similar names of the same type: one is the acronym of the other ("LLM" and
   "large language model"), or their spelling is nearly identical ("Leiden algorithm"
   and "Leiden algorithms");
3. near-identical meaning: cosine similarity of "name (type): description" embeddings
   above a threshold, for the same type, when the names share a word.

Relations are then re-pointed to the merged entities and aggregated per pair.
"""

import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import numpy as np

from app.graph.extraction import ChunkExtraction, RawEntity, normalize_name
from app.providers.base import Embedder

NAME_SIMILARITY = 0.88
EMBEDDING_SIMILARITY = 0.92
MAX_DESCRIPTIONS = 4


@dataclass(slots=True)
class Entity:
    """One resolved entity: every mention merged into it, its aliases and source chunks."""

    id: uuid.UUID
    name: str
    type: str
    description: str
    aliases: list[str]
    chunk_ids: list[uuid.UUID]
    mentions: int
    embedding: list[float] = field(default_factory=list)


@dataclass(slots=True)
class Relation:
    """All mentions of a relation between two resolved entities, aggregated."""

    id: uuid.UUID
    source_id: uuid.UUID
    target_id: uuid.UUID
    description: str
    weight: float
    chunk_ids: list[uuid.UUID]


@dataclass(slots=True)
class Merge:
    """One merge decision, shown in the pipeline view."""

    kept: str
    merged: str
    reason: str  # "same name" | "acronym" | "similar name" | "similar meaning 0.95"


@dataclass(slots=True)
class ResolvedGraph:
    """The resolved graph, the merges that produced it, and the mention count before."""

    entities: list[Entity]
    relations: list[Relation]
    merges: list[Merge]
    raw_entities: int
    raw_relations: int


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.parent[max(ra, rb)] = min(ra, rb)
        return True


def _acronym(key: str) -> str:
    words = key.split()
    return "".join(w[0] for w in words) if len(words) > 1 else ""


_DIGITS = re.compile(r"\d+")


def _similar_names(a: str, b: str) -> str | None:
    if a.replace(" ", "") == _acronym(b) or b.replace(" ", "") == _acronym(a):
        return "acronym"
    if _DIGITS.findall(a) != _DIGITS.findall(b):
        return None  # "section 1" and "section 2", "gpt 3" and "gpt 4" are different things
    if min(len(a), len(b)) >= 5 and SequenceMatcher(None, a, b).ratio() >= NAME_SIMILARITY:
        return "similar name"
    return None


def _compatible(type_a: str, type_b: str) -> bool:
    return type_a == type_b or "other" in (type_a, type_b)


def entity_text(name: str, kind: str, description: str) -> str:
    """Text embedded for an entity in pass 3 and in Neo4j's vector index."""
    return f"{name} ({kind}): {description}".strip()


def entity_id(document_id: uuid.UUID, key: str) -> uuid.UUID:
    """Deterministic entity id: the same name in the same document always gets the same id."""
    return uuid.uuid5(document_id, f"entity:{key}")


async def resolve(
    document_id: uuid.UUID,
    extractions: list[ChunkExtraction],
    embedder: Embedder,
    *,
    embedding_similarity: float = EMBEDDING_SIMILARITY,
) -> ResolvedGraph:
    # Pass 1: one group per normalised name.
    """Merge every chunk's mentions into entities (three passes, see the module
    docstring) and aggregate their relations."""
    groups: dict[str, list[RawEntity]] = defaultdict(list)
    for extraction in extractions:
        for raw in extraction.entities:
            groups[raw.key].append(raw)
    # Most mentioned first, then the name with most words, then the shortest: a merge
    # keeps "large language model" over "LLM" and "leiden algorithm" over its plural.
    keys = sorted(groups, key=lambda k: (-len(groups[k]), -len(k.split()), len(k), k))
    if not keys:
        return ResolvedGraph([], [], [], 0, sum(len(e.relations) for e in extractions))

    def surface(key: str) -> str:
        return Counter(r.name for r in groups[key]).most_common(1)[0][0]

    def kind(key: str) -> str:
        return Counter(r.type for r in groups[key]).most_common(1)[0][0]

    merges = [
        Merge(kept=surface(key), merged=name, reason="same name")
        for key in keys
        for name in sorted({r.name for r in groups[key]} - {surface(key)})
    ]

    texts = [
        entity_text(surface(k), kind(k), next((r.description for r in groups[k]), "")) for k in keys
    ]
    vectors = np.asarray(await embedder.embed(texts), dtype=np.float64)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    unit = vectors / np.where(norms == 0, 1, norms)
    similarity = unit @ unit.T

    # Passes 2 and 3 over pairs of groups; the union keeps the first key's name.
    uf = _UnionFind(len(keys))
    for i, a in enumerate(keys):
        for j in range(i + 1, len(keys)):
            b = keys[j]
            if not _compatible(kind(a), kind(b)):
                continue
            reason = _similar_names(a, b)
            if (
                reason is None
                and similarity[i, j] >= embedding_similarity
                and set(a.split()) & set(b.split())
            ):
                reason = f"similar meaning {similarity[i, j]:.2f}"
            if reason and uf.union(i, j):
                merges.append(
                    Merge(kept=surface(keys[uf.find(i)]), merged=surface(b), reason=reason)
                )

    members: dict[int, list[int]] = defaultdict(list)
    for i in range(len(keys)):
        members[uf.find(i)].append(i)

    entities: list[Entity] = []
    key_to_entity: dict[str, Entity] = {}
    for root, indexes in members.items():
        raws = [r for i in indexes for r in groups[keys[i]]]
        root_key = keys[root]
        descriptions = list(dict.fromkeys(r.description for r in raws if r.description))
        entity = Entity(
            id=entity_id(document_id, root_key),
            name=surface(root_key),
            type=Counter(r.type for r in raws if r.type != "other").most_common(1)[0][0]
            if any(r.type != "other" for r in raws)
            else "other",
            description=" ".join(descriptions[:MAX_DESCRIPTIONS]),
            aliases=sorted({r.name for r in raws} - {surface(root_key)}),
            chunk_ids=list(dict.fromkeys(r.chunk_id for r in raws)),
            mentions=len(raws),
            embedding=[float(x) for x in vectors[root]],
        )
        entities.append(entity)
        for i in indexes:
            key_to_entity[keys[i]] = entity

    # Relations: re-point to entities, then aggregate per unordered pair.
    pairs: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[str, int, uuid.UUID, bool]]] = defaultdict(
        list
    )
    raw_relations = 0
    for extraction in extractions:
        for rel in extraction.relations:
            raw_relations += 1
            source = key_to_entity.get(normalize_name(rel.source))
            target = key_to_entity.get(normalize_name(rel.target))
            if source is None or target is None or source.id == target.id:
                continue
            forward = str(source.id) < str(target.id)
            pair = (source.id, target.id) if forward else (target.id, source.id)
            pairs[pair].append((rel.description, rel.strength, rel.chunk_id, forward))

    relations = []
    for (first, second), items in pairs.items():
        # Keep the direction most mentions used, so "A acquired B" stays readable.
        forward_votes = sum(1 if f else -1 for *_, f in items)
        source_id, target_id = (first, second) if forward_votes >= 0 else (second, first)
        descriptions = list(dict.fromkeys(d for d, *_ in items if d))
        relations.append(
            Relation(
                id=uuid.uuid5(document_id, f"relation:{first}:{second}"),
                source_id=source_id,
                target_id=target_id,
                description=" ".join(descriptions[:MAX_DESCRIPTIONS]),
                weight=float(sum(s for _, s, _, _ in items)),
                chunk_ids=list(dict.fromkeys(c for _, _, c, _ in items)),
            )
        )

    entities.sort(key=lambda e: (-e.mentions, e.name))
    return ResolvedGraph(
        entities=entities,
        relations=relations,
        merges=merges,
        raw_entities=sum(len(g) for g in groups.values()),
        raw_relations=raw_relations,
    )
