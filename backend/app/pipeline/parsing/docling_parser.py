"""The default parser: IBM Docling (MIT), with its layout and table models, OCR off.

Docling labels each region of a page (title, section header, paragraph, list item,
table, picture, caption, page header...) and rebuilds table structure. This module maps
its document onto Lumen's blocks:

- titles and section headers become headings; page headers and footers are dropped;
- tables become one block of Markdown, with their caption in front;
- pictures become `Figure`s (box and caption) and their caption a body block, so the
  caption stays searchable and a figure description can be added later;
- every block keeps a page box, so citations still highlight on the page.

The document is converted a few pages at a time, so the pipeline view still gets one
progress event per page. OCR is off on purpose: a scanned PDF yields no text and fails
the chunk stage with a clear message.
"""

import logging
import re
import threading
from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import (
    DocItemLabel,
    DoclingDocument,
    GroupItem,
    ListItem,
    PictureItem,
    ProvenanceItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)

from app.pipeline.parsing.model import BBox, BlockKind, Figure, Page, ParsedDocument, TextBlock

logger = logging.getLogger(__name__)

PAGE_BATCH = 4  # pages per conversion: progress granularity vs. per-call overhead
TITLE_LEVEL = 0  # raw level of a document title, before levels are normalised
# "2", "2.3" or "4.1.2." at the start of a heading gives its depth. One or two digits per
# part, so a year such as "2026 results" is not read as a section number.
SECTION_NUMBER = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,5})\.?\s+\S")
MAX_NUMBERED_HEADING_WORDS = 12

# Docling's pipeline is not documented as thread-safe; arq can run jobs concurrently.
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _converter() -> DocumentConverter:
    options = PdfPipelineOptions()
    options.do_ocr = False  # text layer only, for now
    options.do_table_structure = True
    # Nothing that needs page images or extra models: figures are only located.
    options.generate_page_images = False
    options.generate_picture_images = False
    options.do_picture_classification = False
    options.do_picture_description = False
    options.do_code_enrichment = False
    options.do_formula_enrichment = False
    # One page per model call: on a 20-page PDF of tables it cut the peak by ~330 MB and
    # was no slower on the CPU (the default batches 4 pages).
    options.layout_batch_size = 1
    options.table_batch_size = 1
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def warm_up() -> None:
    """Load Docling's models (downloading them on first use), so the first upload does
    not wait for it. Blocking: run it in a thread."""
    with _lock:
        _converter().initialize_pipeline(InputFormat.PDF)


def parse_with_docling(
    path: Path, on_page: Callable[[int, int], None] | None = None
) -> ParsedDocument:
    """Parse a PDF with Docling. `on_page(done, total)` is called once per page."""
    parsed = ParsedDocument(parser="docling")
    sizes: dict[int, Page] = {}
    start, total = 1, None
    with _lock:
        converter = _converter()
        while total is None or start <= total:
            end = start + PAGE_BATCH - 1
            result = converter.convert(path, page_range=(start, end))
            total = result.input.page_count
            doc = result.document
            last = min(end, total)
            for number in range(start, last + 1):
                size = doc.pages.get(number)
                if size is not None:
                    sizes[number] = Page(number, float(size.size.width), float(size.size.height))
                elif sizes:  # Docling skipped the page: assume the previous page's size
                    prev = sizes[max(sizes)]
                    sizes[number] = Page(number, prev.width, prev.height)
                else:
                    sizes[number] = Page(number, 612.0, 792.0)  # US Letter
                parsed.pages.append(sizes[number])
            collect(doc, sizes, parsed)
            if on_page:
                for number in range(start, last + 1):
                    on_page(number, total)
            start = end + 1
    assign_heading_levels(parsed.blocks)
    return parsed


def collect(doc: DoclingDocument, pages: dict[int, Page], parsed: ParsedDocument) -> None:
    """Append the blocks and figures of a Docling document, in reading order.

    Headings keep Docling's raw level (TITLE_LEVEL for a title) until
    `assign_heading_levels` runs over the whole document."""
    # Captions are emitted with their table or picture, wherever they sit in the tree.
    captions = {
        ref.cref
        for item, _ in doc.iterate_items(traverse_pictures=True)
        if isinstance(item, TableItem | PictureItem)
        for ref in item.captions
    }

    def add(text: str, provs: Iterable[ProvenanceItem], kind: BlockKind, level: int | None) -> None:
        for piece, prov in _pieces(text, list(provs)):
            bbox = to_bbox(prov, pages)
            if bbox is not None and piece:
                parsed.blocks.append(TextBlock(piece, bbox, kind=kind, level=level))

    # Body content only: page headers and footers are in Docling's furniture layer.
    for item, _depth in doc.iterate_items():
        if item.self_ref in captions:
            continue
        if isinstance(item, TableItem):
            caption = item.caption_text(doc).strip()
            table = item.export_to_markdown(doc=doc).strip()  # includes the caption today
            text = table if caption in table else f"{caption}\n\n{table}".strip()
            # A table split over pages keeps its whole text on its first page.
            add(text, item.prov[:1], "table", None)
        elif isinstance(item, PictureItem):
            caption = item.caption_text(doc).strip()
            if item.prov and (bbox := to_bbox(item.prov[0], pages)) is not None:
                parsed.figures.append(Figure(bbox, caption))
            for ref in item.captions:
                node = ref.resolve(doc)
                if isinstance(node, TextItem):
                    add(node.text.strip(), node.prov, "body", None)
        elif isinstance(item, TitleItem):
            add(item.text.strip(), item.prov[:1], "heading", TITLE_LEVEL)
        elif isinstance(item, SectionHeaderItem):
            add(item.text.strip(), item.prov[:1], "heading", int(item.level))
        elif isinstance(item, TextItem) and (heading := numbered_heading(item, doc)) is not None:
            add(heading, item.prov[:1], "heading", 1)
        elif isinstance(item, TextItem):  # paragraphs, list items, footnotes, code...
            add(item.text.strip(), item.prov, "body", None)


def numbered_heading(item: TextItem, doc: DoclingDocument) -> str | None:
    """The text of a numbered heading that Docling labelled as a list item or a paragraph,
    or None.

    Docling often reads "3. Results" as a one-item numbered list. A short line that starts
    with a section number, does not end like a sentence, and is either plain text or the
    only item of its list is taken as a heading; real numbered lists have several items."""
    if isinstance(item, ListItem):
        parent = item.parent.resolve(doc) if item.parent else None
        if not isinstance(parent, GroupItem) or len(parent.children) != 1:
            return None
        marker = item.marker.strip()
        text = f"{marker} {item.text.strip()}" if marker and marker[0].isdigit() else item.text
    elif item.label == DocItemLabel.TEXT:
        text = item.text
    else:
        return None
    text = text.strip()
    if (
        not SECTION_NUMBER.match(text)
        or len(text.split()) > MAX_NUMBERED_HEADING_WORDS
        or text[-1] in ".:;,!?"
    ):
        return None
    return text


def _pieces(text: str, provs: list[ProvenanceItem]) -> list[tuple[str, ProvenanceItem]]:
    """Split a block's text over its boxes (a paragraph that runs onto the next page)."""
    if not provs:
        return []
    if len(provs) == 1:
        return [(text, provs[0])]
    pieces = [(text[p.charspan[0] : p.charspan[1]].strip(), p) for p in provs]
    if all(piece for piece, _ in pieces):
        return pieces
    return [(text, provs[0])]  # spans do not match the text: keep it whole


def to_bbox(prov: ProvenanceItem, pages: dict[int, Page]) -> BBox | None:
    """Docling's box (often bottom-left origin) as a top-left box clipped to its page."""
    page = pages.get(prov.page_no)
    if page is None:
        return None
    box = prov.bbox.to_top_left_origin(page.height)
    x0, x1 = sorted(max(0.0, min(page.width, v)) for v in (box.l, box.r))
    top, bottom = sorted(max(0.0, min(page.height, v)) for v in (box.t, box.b))
    if x1 <= x0 or bottom <= top:
        return None
    return BBox(prov.page_no, x0, top, x1, bottom)


def assign_heading_levels(blocks: list[TextBlock]) -> None:
    """Give headings levels from 1. Docling marks most section headers level 1, so a
    section number ("2.3 Results" is level 2) wins when there is one, and when the
    document has a title, the title is level 1 and every section sits below it.
    Without a title label, an unnumbered first heading above numbered ones is the title."""
    headings = [b for b in blocks if b.kind == "heading"]
    if (
        headings
        and not any(b.level == TITLE_LEVEL for b in headings)
        and not SECTION_NUMBER.match(headings[0].text)
        and any(SECTION_NUMBER.match(b.text) for b in headings[1:])
    ):
        # Docling often labels the title as a section header: an unnumbered first
        # heading above numbered sections is the title.
        headings[0].level = TITLE_LEVEL
    offset = 1 if any(b.level == TITLE_LEVEL for b in headings) else 0
    for block in headings:
        if block.level == TITLE_LEVEL:
            block.level = 1
            continue
        match = SECTION_NUMBER.match(block.text)
        depth = len(match.group(1).split(".")) if match else max(1, block.level or 1)
        block.level = depth + offset
