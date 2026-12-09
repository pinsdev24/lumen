"""PDF parsing: text blocks with page coordinates and heading detection.

Built on pdfplumber (MIT). Words carry font size and font name, which is enough to
rebuild lines, group them into blocks, and tell headings from body text. Every block
keeps its bounding box, so a chunk built from it can be highlighted on the page later.
Coordinates are PDF points with the origin at the top-left of the page.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Literal

import pdfplumber

BlockKind = Literal["heading", "body"]

LINE_TOLERANCE = 3.0  # points: words whose tops differ by less sit on the same line
HEADING_SIZE_RATIO = 1.15  # a line this much larger than body text is a heading
MAX_HEADING_WORDS = 20


@dataclass(frozen=True, slots=True)
class BBox:
    """A rectangle on one page, in PDF points from the top-left corner."""

    page: int
    x0: float
    top: float
    x1: float
    bottom: float

    def union(self, other: "BBox") -> "BBox":
        return BBox(
            self.page,
            min(self.x0, other.x0),
            min(self.top, other.top),
            max(self.x1, other.x1),
            max(self.bottom, other.bottom),
        )

    def as_dict(self) -> dict[str, float | int]:
        return {
            "page": self.page,
            "x0": round(self.x0, 2),
            "top": round(self.top, 2),
            "x1": round(self.x1, 2),
            "bottom": round(self.bottom, 2),
        }


@dataclass(slots=True)
class Line:
    """One line of text with its box and dominant font."""

    text: str
    bbox: BBox
    size: float
    bold: bool

    @property
    def height(self) -> float:
        return self.bbox.bottom - self.bbox.top


@dataclass(slots=True)
class TextBlock:
    """A paragraph or heading: consecutive lines that belong together."""

    text: str
    bbox: BBox
    size: float
    bold: bool
    kind: BlockKind = "body"
    level: int | None = None

    @property
    def page(self) -> int:
        return self.bbox.page

    @property
    def word_count(self) -> int:
        return len(self.text.split())


@dataclass(frozen=True, slots=True)
class Page:
    """Page size, used to scale highlight boxes in the PDF viewer."""

    number: int
    width: float
    height: float


@dataclass(slots=True)
class ParsedDocument:
    """The parse stage's result, handed in memory to the chunk stage."""

    pages: list[Page] = field(default_factory=list)
    blocks: list[TextBlock] = field(default_factory=list)

    @property
    def headings(self) -> list[TextBlock]:
        return [b for b in self.blocks if b.kind == "heading"]


def _lines_from_words(words: list[dict[str, Any]], page: int) -> list[Line]:
    words = sorted(words, key=lambda w: (round(w["top"] / LINE_TOLERANCE), w["x0"]))
    lines: list[list[dict[str, Any]]] = []
    for word in words:
        if lines and abs(lines[-1][0]["top"] - word["top"]) < LINE_TOLERANCE:
            lines[-1].append(word)
        else:
            lines.append([word])
    result = []
    for group in lines:
        group.sort(key=lambda w: w["x0"])
        bbox = BBox(
            page,
            min(w["x0"] for w in group),
            min(w["top"] for w in group),
            max(w["x1"] for w in group),
            max(w["bottom"] for w in group),
        )
        result.append(
            Line(
                text=" ".join(w["text"] for w in group),
                bbox=bbox,
                size=round(median(float(w["size"]) for w in group), 1),
                bold=all("bold" in str(w.get("fontname", "")).lower() for w in group),
            )
        )
    result.sort(key=lambda line: (line.bbox.top, line.bbox.x0))
    return result


def _blocks_from_lines(lines: list[Line]) -> list[TextBlock]:
    """Merge consecutive lines into blocks; a gap, a size change or a style change splits."""
    blocks: list[TextBlock] = []
    previous: Line | None = None
    for line in lines:
        starts_new = (
            previous is None
            or abs(line.size - previous.size) > 0.5
            or line.bold != previous.bold
            or line.bbox.top - previous.bbox.bottom > max(previous.height, line.height) * 0.8
        )
        if starts_new:
            blocks.append(TextBlock(line.text, line.bbox, line.size, line.bold))
        else:
            block = blocks[-1]
            block.text = f"{block.text} {line.text}"
            block.bbox = block.bbox.union(line.bbox)
        previous = line
    return blocks


def _body_size(blocks: list[TextBlock]) -> float:
    sizes: Counter[float] = Counter()
    for block in blocks:
        sizes[block.size] += block.word_count
    return sizes.most_common(1)[0][0] if sizes else 0.0


def classify_headings(blocks: list[TextBlock]) -> None:
    """Mark heading blocks and give each a level: 1 for the largest heading size."""
    body = _body_size(blocks)
    if not body:
        return
    candidates = [
        b
        for b in blocks
        if b.word_count <= MAX_HEADING_WORDS
        and (
            b.size >= body * HEADING_SIZE_RATIO
            or (b.bold and b.size >= body and not b.text.rstrip().endswith("."))
        )
    ]
    sizes = sorted({b.size for b in candidates}, reverse=True)
    for block in candidates:
        block.kind = "heading"
        block.level = sizes.index(block.size) + 1


def parse_pdf(path: Path, on_page: Callable[[int, int], None] | None = None) -> ParsedDocument:
    """Parse a PDF into pages and text blocks. `on_page(done, total)` reports progress."""
    parsed = ParsedDocument()
    with pdfplumber.open(path) as pdf:
        total = len(pdf.pages)
        for index, page in enumerate(pdf.pages, start=1):
            parsed.pages.append(Page(index, float(page.width), float(page.height)))
            words = page.extract_words(extra_attrs=["size", "fontname"], use_text_flow=True)
            parsed.blocks.extend(_blocks_from_lines(_lines_from_words(words, index)))
            if on_page:
                on_page(index, total)
    classify_headings(parsed.blocks)
    return parsed
