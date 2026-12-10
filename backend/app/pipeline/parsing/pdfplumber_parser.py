"""The light parser: pdfplumber (MIT), no models.

Words carry font size and font name, which is enough to rebuild lines, group them into
blocks, and tell headings from body text. Every block keeps its bounding box.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

import pdfplumber

from app.pipeline.parsing.model import BBox, Page, ParsedDocument, TextBlock

LINE_TOLERANCE = 3.0  # points: words whose tops differ by less sit on the same line
HEADING_SIZE_RATIO = 1.15  # a line this much larger than body text is a heading
MAX_HEADING_WORDS = 20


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


def parse_with_pdfplumber(
    path: Path, on_page: Callable[[int, int], None] | None = None
) -> ParsedDocument:
    """Parse a PDF into pages and text blocks. `on_page(done, total)` reports progress."""
    parsed = ParsedDocument(parser="pdfplumber")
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
