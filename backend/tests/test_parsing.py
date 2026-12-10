from pathlib import Path

import pytest
from docling_core.types.doc import (
    BoundingBox,
    ContentLayer,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from app.pipeline.parsing import Page, ParsedDocument, ParserName, parse_pdf
from app.pipeline.parsing.docling_parser import assign_heading_levels, collect
from tests.pdfs import write_sample_pdf

PARSERS = ["pdfplumber", pytest.param("docling", marks=pytest.mark.docling)]
A4 = (595.0, 842.0)


# Both parsers, on a real PDF. The docling cases load Docling's models.


@pytest.mark.parametrize("parser", PARSERS)
def test_parses_headings_with_levels_and_body_blocks(tmp_path: Path, parser: ParserName) -> None:
    pdf = write_sample_pdf(tmp_path / "doc.pdf", sections=3)
    progress: list[tuple[int, int]] = []

    parsed = parse_pdf(pdf, lambda done, total: progress.append((done, total)), parser=parser)

    assert parsed.parser == parser
    headings = [(h.text, h.level) for h in parsed.headings]
    assert headings[0] == ("Lumen Test Document", 1)
    sections = [h for h in headings if h[0].startswith("Section")]
    assert [text for text, _ in sections] == ["Section 1", "Section 2", "Section 3"]
    assert all(level is not None and level >= 1 for _, level in sections)
    if parser == "pdfplumber":
        assert all(level == 2 for _, level in sections)
    body = [b for b in parsed.blocks if b.kind == "body"]
    assert body[0].text.startswith("Paragraph 1.1.")
    if parser == "pdfplumber":
        assert len(body) == 9
    # Docling may group neighbouring paragraphs into one region: check none is lost.
    text = " ".join(b.text for b in body)
    markers = [f"Paragraph {s}.{p}." for s in range(1, 4) for p in range(1, 4)]
    positions = [text.find(m) for m in markers]
    assert all(pos >= 0 for pos in positions) and positions == sorted(positions)
    total = len(parsed.pages)
    assert progress == [(n, total) for n in range(1, total + 1)]


@pytest.mark.parametrize("parser", PARSERS)
def test_blocks_keep_page_coordinates(tmp_path: Path, parser: ParserName) -> None:
    parsed = parse_pdf(write_sample_pdf(tmp_path / "doc.pdf", sections=6), parser=parser)

    assert len(parsed.pages) >= 2
    assert [p.number for p in parsed.pages] == list(range(1, len(parsed.pages) + 1))
    assert {b.page for b in parsed.blocks} == {p.number for p in parsed.pages}
    for block in parsed.blocks:
        page = parsed.pages[block.page - 1]
        assert 0 <= block.bbox.x0 < block.bbox.x1 <= page.width
        assert 0 <= block.bbox.top < block.bbox.bottom <= page.height


# Docling's document mapped onto blocks, on hand-built documents: no models needed.


def _prov(page: int, l: float, t: float, r: float, b: float, span: int = 0) -> ProvenanceItem:  # noqa: E741
    """A box in Docling's usual bottom-left origin (t > b)."""
    bbox = BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.BOTTOMLEFT)
    return ProvenanceItem(page_no=page, bbox=bbox, charspan=(0, span))


def _doc(pages: int = 1) -> tuple[DoclingDocument, dict[int, Page]]:
    doc = DoclingDocument(name="test")
    for n in range(1, pages + 1):
        doc.add_page(page_no=n, size=Size(width=A4[0], height=A4[1]))
    return doc, {n: Page(n, *A4) for n in range(1, pages + 1)}


def _parse(doc: DoclingDocument, pages: dict[int, Page]) -> ParsedDocument:
    parsed = ParsedDocument(parser="docling", pages=list(pages.values()))
    collect(doc, pages, parsed)
    assign_heading_levels(parsed.blocks)
    return parsed


def test_docling_boxes_are_flipped_to_a_top_left_origin() -> None:
    doc, pages = _doc()
    doc.add_text(DocItemLabel.TEXT, "Body text.", prov=_prov(1, 72, 770, 300, 750, 10))

    (block,) = _parse(doc, pages).blocks

    assert (block.text, block.kind, block.page) == ("Body text.", "body", 1)
    assert block.bbox.x0 == 72 and block.bbox.x1 == 300
    assert block.bbox.top == pytest.approx(842 - 770)
    assert block.bbox.bottom == pytest.approx(842 - 750)


def test_docling_title_sits_above_sections_and_numbers_give_depth() -> None:
    doc, pages = _doc()
    doc.add_title("Annual report", prov=_prov(1, 72, 800, 400, 780, 13))
    doc.add_heading("Overview", level=1, prov=_prov(1, 72, 760, 300, 745, 8))
    doc.add_heading("2 Results", level=1, prov=_prov(1, 72, 700, 300, 685, 9))
    doc.add_heading("2.1 Revenue", level=1, prov=_prov(1, 72, 640, 300, 625, 11))
    doc.add_heading("2026 outlook", level=1, prov=_prov(1, 72, 600, 300, 585, 12))

    levels = [(h.text, h.level) for h in _parse(doc, pages).headings]

    assert levels == [
        ("Annual report", 1),
        ("Overview", 2),
        ("2 Results", 2),
        ("2.1 Revenue", 3),
        ("2026 outlook", 2),  # a year, not a section number
    ]


def test_docling_unnumbered_first_heading_above_numbered_sections_is_the_title() -> None:
    doc, pages = _doc()
    doc.add_heading("Annual report 2025", level=1, prov=_prov(1, 72, 800, 400, 780, 18))
    doc.add_heading("1. About us", level=1, prov=_prov(1, 72, 760, 300, 745, 11))
    doc.add_heading("2. Results", level=1, prov=_prov(1, 72, 700, 300, 685, 10))

    assert [h.level for h in _parse(doc, pages).headings] == [1, 2, 2]


def test_docling_without_a_title_starts_sections_at_level_one() -> None:
    doc, pages = _doc()
    doc.add_heading("1 Introduction", level=1, prov=_prov(1, 72, 760, 300, 745, 14))
    doc.add_heading("1.2 Scope", level=1, prov=_prov(1, 72, 700, 300, 685, 9))
    doc.add_heading("Background", level=1, prov=_prov(1, 72, 640, 300, 625, 10))

    assert [h.level for h in _parse(doc, pages).headings] == [1, 2, 1]


def test_docling_page_headers_and_footers_are_dropped() -> None:
    doc, pages = _doc()
    doc.add_text(
        DocItemLabel.PAGE_HEADER,
        "Saltmarsh Trust · 2026",
        prov=_prov(1, 72, 830, 300, 820, 22),
        content_layer=ContentLayer.FURNITURE,
    )
    doc.add_text(DocItemLabel.TEXT, "Real content.", prov=_prov(1, 72, 700, 300, 680, 13))

    assert [b.text for b in _parse(doc, pages).blocks] == ["Real content."]


def test_docling_tables_become_markdown_blocks_with_their_caption() -> None:
    doc, pages = _doc()
    caption = doc.add_text(
        DocItemLabel.CAPTION, "Table 1: Visitors", prov=_prov(1, 72, 520, 300, 505, 17)
    )
    cells = [
        TableCell(
            text=text,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
            column_header=r == 0,
        )
        for r, row in enumerate([["Year", "Visitors"], ["2025", "41,200"]])
        for c, text in enumerate(row)
    ]
    table = doc.add_table(
        data=TableData(num_rows=2, num_cols=2, table_cells=cells),
        caption=caption,
        prov=_prov(1, 72, 500, 400, 420),
    )
    doc.add_text(DocItemLabel.TEXT, "After the table.", prov=_prov(1, 72, 400, 300, 380, 16))
    assert table.captions

    parsed = _parse(doc, pages)

    assert [b.kind for b in parsed.blocks] == ["table", "body"]
    (block,) = parsed.tables
    assert block.text.startswith("Table 1: Visitors\n\n")
    assert block.text.count("Table 1: Visitors") == 1
    assert "| Year" in " ".join(block.text.split()) and "41,200" in block.text
    assert block.bbox.top == pytest.approx(842 - 500)


def test_docling_figures_are_kept_and_their_caption_is_searchable_text() -> None:
    doc, pages = _doc()
    caption = doc.add_text(
        DocItemLabel.CAPTION, "Figure 2: Tide levels", prov=_prov(1, 72, 300, 300, 285, 21)
    )
    doc.add_picture(caption=caption, prov=_prov(1, 72, 600, 500, 310))

    parsed = _parse(doc, pages)

    (figure,) = parsed.figures
    assert figure.caption == "Figure 2: Tide levels"
    assert figure.bbox.top == pytest.approx(842 - 600)
    assert [(b.text, b.kind) for b in parsed.blocks] == [("Figure 2: Tide levels", "body")]


def test_docling_paragraph_over_two_pages_is_split_on_its_spans() -> None:
    doc, pages = _doc(pages=2)
    text = "Starts on one page and ends on the next."
    item = doc.add_text(DocItemLabel.TEXT, text, prov=_prov(1, 72, 80, 500, 60))
    item.prov[0].charspan = (0, 20)
    item.prov.append(_prov(2, 72, 800, 500, 780))
    item.prov[1].charspan = (20, len(text))

    blocks = _parse(doc, pages).blocks

    assert [(b.page, b.text) for b in blocks] == [
        (1, "Starts on one page a"),
        (2, "nd ends on the next."),
    ]


def test_docling_numbered_headings_read_as_list_items_or_text_are_headings() -> None:
    doc, pages = _doc()
    doc.add_title("Annual report", prov=_prov(1, 72, 800, 400, 780, 13))
    lone = doc.add_list_group()
    doc.add_list_item(
        "About us", enumerated=True, marker="1.", parent=lone, prov=_prov(1, 72, 760, 300, 745, 8)
    )
    doc.add_text(DocItemLabel.TEXT, "We supply water.", prov=_prov(1, 72, 740, 300, 725, 16))
    doc.add_text(DocItemLabel.TEXT, "2. The year in brief", prov=_prov(1, 72, 700, 300, 685, 20))
    doc.add_text(DocItemLabel.TEXT, "3 wells were drilled.", prov=_prov(1, 72, 680, 300, 665, 21))
    steps = doc.add_list_group()
    for n, step in enumerate(["Open the valve", "Read the gauge"], start=1):
        doc.add_list_item(
            step,
            enumerated=True,
            marker=f"{n}.",
            parent=steps,
            prov=_prov(1, 72, 600 - n * 20, 300, 590 - n * 20, len(step)),
        )

    parsed = _parse(doc, pages)

    assert [(h.text, h.level) for h in parsed.headings] == [
        ("Annual report", 1),
        ("1. About us", 2),
        ("2. The year in brief", 2),
    ]
    body = [b.text for b in parsed.blocks if b.kind == "body"]
    assert body == ["We supply water.", "3 wells were drilled.", "Open the valve", "Read the gauge"]


SAMPLE = Path(__file__).parents[2] / "samples" / "saltmarsh-annual-report.pdf"


@pytest.mark.docling
def test_docling_reads_the_sample_report_like_pdfplumber() -> None:
    """The sample report is plain text under numbered headings: both parsers should give
    the same outline and the same words per section."""
    from app.pipeline.chunking import structure_chunks

    plumber = parse_pdf(SAMPLE, parser="pdfplumber")
    docling = parse_pdf(SAMPLE, parser="docling")

    def outline(p: ParsedDocument) -> list[tuple[str, int | None]]:
        return [(h.text, h.level) for h in p.headings]

    assert outline(docling) == outline(plumber)
    ours, theirs = structure_chunks(docling.blocks), structure_chunks(plumber.blocks)
    assert [c.heading_path for c in ours] == [c.heading_path for c in theirs]
    for a, b in zip(ours, theirs, strict=True):
        words_a, words_b = set(a.text.split()), set(b.text.split())
        assert len(words_a ^ words_b) <= 3, (
            a.heading_path[-1],
            words_a - words_b,
            words_b - words_a,
        )
