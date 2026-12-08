from pathlib import Path

from app.pipeline.parsing import parse_pdf
from tests.pdfs import write_sample_pdf


def test_parses_headings_with_levels_and_body_blocks(tmp_path: Path) -> None:
    pdf = write_sample_pdf(tmp_path / "doc.pdf", sections=3)
    progress: list[tuple[int, int]] = []

    parsed = parse_pdf(pdf, on_page=lambda done, total: progress.append((done, total)))

    headings = [(h.text, h.level) for h in parsed.headings]
    assert headings[0] == ("Lumen Test Document", 1)
    assert [h for h in headings if h[0].startswith("Section")] == [
        ("Section 1", 2),
        ("Section 2", 2),
        ("Section 3", 2),
    ]
    body = [b for b in parsed.blocks if b.kind == "body"]
    assert len(body) == 9
    assert body[0].text.startswith("Paragraph 1.1.")
    assert progress[-1] == (len(parsed.pages), len(parsed.pages))


def test_blocks_keep_page_coordinates(tmp_path: Path) -> None:
    parsed = parse_pdf(write_sample_pdf(tmp_path / "doc.pdf", sections=6))

    assert len(parsed.pages) >= 2
    for block in parsed.blocks:
        page = parsed.pages[block.page - 1]
        assert 0 <= block.bbox.x0 < block.bbox.x1 <= page.width
        assert 0 <= block.bbox.top < block.bbox.bottom <= page.height
