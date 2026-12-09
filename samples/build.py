"""Render the sample documents in samples/src/*.md to PDF.

The samples are original texts written for Lumen (MIT, like the code), so the eval
sets can name exact evidence. Headings get larger bold type, which the parser uses to
detect sections. Run from the repository root:

    cd backend && uv run python ../samples/build.py [name ...]

With names (such as harbourline-outage-review), only those samples are rendered.
"""

import sys
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).parent


def render(source: Path, target: Path) -> None:
    pdf = FPDF(format="A4")
    pdf.set_margins(22, 20, 22)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.set_title(source.stem.replace("-", " ").title())
    pdf.set_author("Lumen sample document")
    pdf.add_page()
    for block in source.read_text(encoding="utf-8").split("\n\n"):
        text = " ".join(block.split())
        if not text:
            continue
        if text.startswith("# "):
            pdf.set_font("Helvetica", "B", 20)
            pdf.multi_cell(0, 9, text[2:])
            pdf.ln(4)
        elif text.startswith("### "):
            pdf.ln(1)
            pdf.set_font("Helvetica", "B", 12)
            pdf.multi_cell(0, 6, text[4:])
            pdf.ln(1)
        elif text.startswith("## "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(0, 7, text[3:])
            pdf.ln(1.5)
        else:
            pdf.set_font("Helvetica", "", 11)
            pdf.multi_cell(0, 5.6, text)
            pdf.ln(2.5)
    pdf.output(str(target))


def main() -> int:
    names = set(sys.argv[1:])
    for source in sorted((ROOT / "src").glob("*.md")):
        if names and source.stem not in names:
            continue
        target = ROOT / f"{source.stem}.pdf"
        render(source, target)
        print(f"wrote {target.relative_to(ROOT.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
