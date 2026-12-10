# 0006. Parse PDFs with pdfplumber; keep Docling as a later option

- Status: superseded by [0014](0014-docling-parsing.md) (default parser only)
- Date: 2026-12-08

## Context

Parsing must return text with page coordinates (for citation highlights) and enough
layout signal to find headings (for structure-aware chunking). Candidates:

| Library | License | Notes |
| --- | --- | --- |
| PyMuPDF | AGPL-3.0 | Fast and accurate, but AGPL is a poor fit for an MIT project others may host |
| Docling | MIT | Best layout and table understanding; pulls in PyTorch and model weights (GBs) |
| pdfplumber | MIT | Words with font size, font name and boxes; pure Python, small install |

## Decision

pdfplumber for the default parser. Lines are rebuilt from words, merged into blocks on
gaps and style changes, and headings are found by font size relative to the body text
(plus short bold lines). Every block keeps its bounding box.

## Consequences

- The backend image stays small and builds anywhere; parsing a typical paper takes well
  under a second per page on CPU.
- Tables and multi-column layouts are handled less well than with Docling. The parser
  sits behind one function (`parse_pdf`), so a Docling parser can be added as an option
  without touching chunking.
- Scanned PDFs have no text layer and fail the chunk stage with a clear message; OCR is
  a stretch goal.
