"""What every PDF parser returns: pages, text blocks with page boxes, and figures.

Coordinates are PDF points with the origin at the top-left of the page, so a chunk
built from a block can be highlighted on the page later.
"""

from dataclasses import dataclass, field
from typing import Literal

# heading and body come from both parsers; table only from Docling (Markdown text).
BlockKind = Literal["heading", "body", "table"]
ParserName = Literal["docling", "pdfplumber"]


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
class TextBlock:
    """A paragraph, heading or table: text that belongs together, on one page.

    `size` and `bold` are font hints from pdfplumber, used to find headings; Docling
    labels headings itself and leaves them at their defaults."""

    text: str
    bbox: BBox
    size: float = 0.0
    bold: bool = False
    kind: BlockKind = "body"
    level: int | None = None

    @property
    def page(self) -> int:
        return self.bbox.page

    @property
    def word_count(self) -> int:
        return len(self.text.split())


@dataclass(frozen=True, slots=True)
class Figure:
    """A picture or chart found on a page. Its caption, if any, is also a text block.

    Kept so figures can be described later (e.g. by a vision model) and indexed like
    text; nothing is done with them yet."""

    bbox: BBox
    caption: str = ""


@dataclass(frozen=True, slots=True)
class Page:
    """Page size, used to scale highlight boxes in the PDF viewer."""

    number: int
    width: float
    height: float


@dataclass(slots=True)
class ParsedDocument:
    """The parse stage's result, handed in memory to the chunk stage."""

    parser: ParserName = "pdfplumber"
    pages: list[Page] = field(default_factory=list)
    blocks: list[TextBlock] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)

    @property
    def headings(self) -> list[TextBlock]:
        return [b for b in self.blocks if b.kind == "heading"]

    @property
    def tables(self) -> list[TextBlock]:
        return [b for b in self.blocks if b.kind == "table"]
