"""Entity and relation extraction from one chunk with an LLM.

Each structure-aware chunk (one section, with its heading path) is sent once, and the
model replies in a fixed JSON Schema. Providers constrain decoding to that schema, so
the reply is valid JSON; it is still validated here, because a small local model can
name a relation endpoint it never listed as an entity.
"""

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.providers.base import ChatMessage, ChatModel, Usage

ENTITY_TYPES = (
    "person",
    "organization",
    "location",
    "event",
    "concept",
    "technology",
    "product",
    "method",
    "metric",
    "other",
)

EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "type": {"type": "string", "enum": list(ENTITY_TYPES)},
                    "description": {"type": "string"},
                },
                "required": ["name", "type", "description"],
                "additionalProperties": False,
            },
        },
        "relations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "target": {"type": "string"},
                    "description": {"type": "string"},
                    "strength": {"type": "integer"},
                },
                "required": ["source", "target", "description", "strength"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["entities", "relations"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = f"""\
You build a knowledge graph from one passage of a document.

Extract:
- entities: the specific, named or clearly identifiable things the passage is about. \
Types: {", ".join(ENTITY_TYPES)}. Use the most complete name the passage gives \
("Ada Lovelace", not "she"). Skip generic words ("the system", "results") and \
section titles. Describe each entity in one sentence, from this passage only.
- relations: how two extracted entities are connected according to the passage. \
source and target must be names from your entity list. Describe the connection in one \
sentence and rate its strength from 1 (weak, implied) to 10 (central, explicit).

Use only what the passage states. Return empty lists if it names nothing specific."""

_ARTICLES = re.compile(r"^(the|a|an)\s+")
_NON_WORD = re.compile(r"[^\w\s]")
_SPACES = re.compile(r"\s+")


def normalize_name(name: str) -> str:
    """The key used to match mentions of one entity: case, accents, punctuation and
    leading articles are ignored ("The U.S. Army" and "us army" match)."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = _NON_WORD.sub("", text)
    text = _SPACES.sub(" ", text).strip()
    return _ARTICLES.sub("", text)


@dataclass(slots=True)
class RawEntity:
    """An entity as one chunk mentions it, before resolution."""

    name: str
    type: str
    description: str
    chunk_id: uuid.UUID

    @property
    def key(self) -> str:
        return normalize_name(self.name)


@dataclass(slots=True)
class RawRelation:
    """A relation between two entities of the same chunk, with a strength from 1 to 10."""

    source: str
    target: str
    description: str
    strength: int
    chunk_id: uuid.UUID


@dataclass(slots=True)
class ChunkExtraction:
    """What the model found in one chunk, and what it cost."""

    chunk_id: uuid.UUID
    entities: list[RawEntity] = field(default_factory=list)
    relations: list[RawRelation] = field(default_factory=list)
    dropped_relations: int = 0
    usage: Usage = field(default_factory=lambda: Usage(0, 0))


def user_prompt(text: str, heading_path: list[str]) -> str:
    """The chunk with its heading path, so the model knows which section it reads."""
    section = " > ".join(heading_path) or "(no heading)"
    return f"Section: {section}\n\nPassage:\n{text.strip()}"


def parse_extraction(
    data: dict[str, Any], chunk_id: uuid.UUID, usage: Usage | None = None
) -> ChunkExtraction:
    """Validate the model's JSON: drop empty or duplicate names, map unknown types to
    "other", and drop relations whose ends are not entities of this chunk."""
    result = ChunkExtraction(chunk_id=chunk_id, usage=usage or Usage(0, 0))
    seen: dict[str, RawEntity] = {}
    for item in data.get("entities") or []:
        name = str(item.get("name", "")).strip()
        key = normalize_name(name)
        if not key or len(key) < 2 or key in seen:
            continue
        kind = str(item.get("type", "other")).lower()
        entity = RawEntity(
            name=name,
            type=kind if kind in ENTITY_TYPES else "other",
            description=str(item.get("description", "")).strip(),
            chunk_id=chunk_id,
        )
        seen[key] = entity
        result.entities.append(entity)
    for item in data.get("relations") or []:
        source, target = str(item.get("source", "")), str(item.get("target", ""))
        source_key, target_key = normalize_name(source), normalize_name(target)
        if source_key not in seen or target_key not in seen or source_key == target_key:
            result.dropped_relations += 1
            continue
        try:
            strength = int(item.get("strength", 5))
        except (TypeError, ValueError):
            strength = 5
        result.relations.append(
            RawRelation(
                source=seen[source_key].name,
                target=seen[target_key].name,
                description=str(item.get("description", "")).strip(),
                strength=min(max(strength, 1), 10),
                chunk_id=chunk_id,
            )
        )
    return result


async def extract_chunk(
    chat: ChatModel,
    chunk_id: uuid.UUID,
    text: str,
    heading_path: list[str],
    *,
    max_tokens: int = 2048,
) -> ChunkExtraction:
    """Extract the entities and relations of one chunk with one structured-output call."""
    data, usage = await chat.complete_json(
        SYSTEM_PROMPT,
        [ChatMessage(role="user", content=user_prompt(text, heading_path))],
        EXTRACTION_SCHEMA,
        max_tokens=max_tokens,
    )
    return parse_extraction(data, chunk_id, usage)
