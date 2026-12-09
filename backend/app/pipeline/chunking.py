"""Two chunking strategies, computed side by side so their effect on retrieval can be
compared on the same questions.

- fixed: a sliding window of N tokens with overlap, blind to document structure.
- structure: one chunk per section (split when a section is too long), each carrying
  its heading path, so a chunk never mixes two sections.

Token counts are approximate (words x 4/3), which is accurate enough for sizing and
avoids tying chunking to one model's tokenizer.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from app.pipeline.parsing import BBox, TextBlock

Strategy = Literal["fixed", "structure"]


def count_tokens(text: str) -> int:
    """Approximate token count (words x 4/3), at least 1."""
    return max(1, round(len(text.split()) * 4 / 3))


def embedding_input(text: str, heading_path: list[str]) -> str:
    """Text sent to the embedder: the heading path gives a chunk its context."""
    if not heading_path:
        return text
    return " > ".join(heading_path) + "\n\n" + text


@dataclass(slots=True)
class ChunkDraft:
    """A chunk before it is stored: text, heading path and the boxes it covers."""

    strategy: Strategy
    ordinal: int
    text: str
    heading_path: list[str]
    bboxes: list[BBox] = field(default_factory=list)

    @property
    def page_start(self) -> int:
        return min(b.page for b in self.bboxes)

    @property
    def page_end(self) -> int:
        return max(b.page for b in self.bboxes)

    @property
    def token_count(self) -> int:
        return count_tokens(self.text)

    def embedding_input(self) -> str:
        return embedding_input(self.text, self.heading_path)


def _merge_boxes(boxes: Iterable[BBox]) -> list[BBox]:
    """One box per (block) region, keeping order and dropping exact duplicates."""
    seen: list[BBox] = []
    for box in boxes:
        if box not in seen:
            seen.append(box)
    return seen


def fixed_chunks(
    blocks: list[TextBlock], max_tokens: int = 300, overlap_tokens: int = 50
) -> list[ChunkDraft]:
    """Sliding windows of about `max_tokens` over the document's words, each
    overlapping the previous one by `overlap_tokens`. Headings are ignored."""
    if overlap_tokens >= max_tokens:
        raise ValueError("overlap must be smaller than the chunk size")
    words: list[tuple[str, BBox]] = [(w, b.bbox) for b in blocks for w in b.text.split()]
    window = max(1, round(max_tokens * 3 / 4))
    step = max(1, window - round(overlap_tokens * 3 / 4))
    chunks: list[ChunkDraft] = []
    for start in range(0, len(words), step):
        piece = words[start : start + window]
        if not piece:
            break
        chunks.append(
            ChunkDraft(
                strategy="fixed",
                ordinal=len(chunks),
                text=" ".join(w for w, _ in piece),
                heading_path=[],
                bboxes=_merge_boxes(b for _, b in piece),
            )
        )
        if start + window >= len(words):
            break
    return chunks


def _split_long_block(block: TextBlock, max_tokens: int) -> list[TextBlock]:
    words = block.text.split()
    size = max(1, round(max_tokens * 3 / 4))
    return [
        TextBlock(" ".join(words[i : i + size]), block.bbox, block.size, block.bold)
        for i in range(0, len(words), size)
    ]


def structure_chunks(blocks: list[TextBlock], max_tokens: int = 400) -> list[ChunkDraft]:
    """One chunk per section, split when a section exceeds `max_tokens`.

    A heading closes the current chunk and updates the heading path, so a chunk never
    spans two sections and always knows where it sits in the outline."""
    chunks: list[ChunkDraft] = []
    path: list[tuple[int, str]] = []  # (level, heading text)
    pending: list[TextBlock] = []

    def flush() -> None:
        if not pending:
            return
        chunks.append(
            ChunkDraft(
                strategy="structure",
                ordinal=len(chunks),
                text="\n\n".join(b.text for b in pending),
                heading_path=[text for _, text in path],
                bboxes=_merge_boxes(b.bbox for b in pending),
            )
        )
        pending.clear()

    for block in blocks:
        if block.kind == "heading":
            flush()
            level = block.level or 1
            path[:] = [(lvl, text) for lvl, text in path if lvl < level]
            path.append((level, block.text))
            continue
        for piece in (
            _split_long_block(block, max_tokens)
            if count_tokens(block.text) > max_tokens
            else [block]
        ):
            current = sum(count_tokens(b.text) for b in pending)
            if pending and current + count_tokens(piece.text) > max_tokens:
                flush()
            pending.append(piece)
    flush()
    return chunks
