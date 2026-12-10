"""PDF parsing: text blocks with page coordinates, headings, tables and figures.

Two parsers return the same `ParsedDocument`:

- docling (default): layout and table models (IBM Docling, MIT). Finds headings, list
  items, tables and figures, and drops page headers and footers. OCR is off: PDFs need
  a text layer.
- pdfplumber: words, fonts and boxes only. Small and fast, no models; headings come
  from font sizes. Choose it with PDF_PARSER=pdfplumber.

See docs/adr/0014-docling-parsing.md.
"""

from collections.abc import Callable
from pathlib import Path

from app.pipeline.parsing.model import (
    BBox,
    BlockKind,
    Figure,
    Page,
    ParsedDocument,
    ParserName,
    TextBlock,
)

__all__ = [
    "BBox",
    "BlockKind",
    "Figure",
    "Page",
    "ParsedDocument",
    "ParserName",
    "TextBlock",
    "parse_pdf",
]


def parse_pdf(
    path: Path,
    on_page: Callable[[int, int], None] | None = None,
    *,
    parser: ParserName,
) -> ParsedDocument:
    """Parse a PDF into pages and blocks. `on_page(done, total)` is called once per page,
    in order. The pipeline passes the PDF_PARSER setting as `parser`."""
    if parser == "docling":
        # Imported here: loading Docling pulls in PyTorch, which takes seconds.
        from app.pipeline.parsing.docling_parser import parse_with_docling

        return parse_with_docling(path, on_page)
    from app.pipeline.parsing.pdfplumber_parser import parse_with_pdfplumber

    return parse_with_pdfplumber(path, on_page)
