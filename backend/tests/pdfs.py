"""Build small PDFs for tests, so fixtures are readable code rather than binary files."""

from pathlib import Path

from fpdf import FPDF

LOREM = (
    "Retrieval augmented generation grounds a language model in source documents. "
    "Each answer cites the passages it used, so a reader can check every claim. "
)


def write_sample_pdf(path: Path, sections: int = 3, paragraphs: int = 3) -> Path:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 22)
    pdf.multi_cell(0, 12, "Lumen Test Document")
    for s in range(1, sections + 1):
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 16)
        pdf.multi_cell(0, 9, f"Section {s}")
        for p in range(1, paragraphs + 1):
            pdf.ln(3)
            pdf.set_font("Helvetica", "", 11)
            pdf.multi_cell(0, 6, f"Paragraph {s}.{p}. " + LOREM * 4)
    pdf.output(str(path))
    return path
