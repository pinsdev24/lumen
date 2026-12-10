# 0014. Parse PDFs with Docling, OCR off; keep pdfplumber as the light option

- Status: accepted
- Date: 2026-12-10
- Supersedes: [0006](0006-pdf-parsing.md) (the default parser, not the data model)

## Context

ADR 0006 chose pdfplumber and kept Docling for later. pdfplumber gives words and fonts,
so headings come from font sizes, tables are read as loose lines of text, page headers
and footers end up in chunks, and figures are invisible. Those are the parts that most
hurt retrieval on real reports. Docling (MIT) runs a layout model and a table-structure
model over each page, labels every region, and keeps a box per region.

## Decision

Docling is the default parser (`PDF_PARSER=docling`); pdfplumber stays behind
`PDF_PARSER=pdfplumber`. Both return the same `ParsedDocument`, so chunking, citations
and highlights did not change.

- OCR is off. A PDF needs a text layer; a scanned one fails the chunk stage with a clear
  message, as before.
- Titles and section headers become headings. Docling marks most section headers
  level 1, so a section number ("2.3 Results") gives the depth when there is one, and a
  document title sits above every section. Docling often labels the title itself as a
  section header, so an unnumbered first heading above numbered ones is the title.
  Docling sometimes reads a numbered heading
  ("3. Results") as a one-item list or as plain text; a short numbered line that does not
  end like a sentence, and is not part of a longer list, is taken as a heading. (On the
  sample report, 3 of 14 section headings were lost without this, and the CI eval gate's
  MRR fell from 0.87 to 0.75.)
- Page headers and footers (Docling's furniture layer) are dropped.
- A table becomes one `table` block of Markdown, caption included.
- A picture becomes a `Figure` (box and caption) and its caption a body block. Figures
  are not described yet: the data model leaves room to add a vision-model description
  later and index it like text.
- A paragraph that runs over a page break is split on Docling's character spans, so each
  page keeps its own highlight box.
- The PDF is converted four pages at a time, so the pipeline view still gets one
  progress event per page.
- On Linux, PyTorch comes from the CPU-only wheel index (`[tool.uv.sources]`); the
  default wheels bundle CUDA and add several GB to the image. macOS keeps the PyPI
  wheels, which use the Apple GPU.

## Consequences

- The backend image and `uv sync` are much larger (PyTorch, a few hundred MB on CPU), and
  Docling downloads its models from Hugging Face on first use (into `HF_HOME`, kept in
  the `models` volume). The worker loads them at start-up, in the background.
- Parsing is slower than pdfplumber (models run on every page), but still small next to
  graph extraction, which makes one model call per chunk.
- Tests that run the whole pipeline use pdfplumber; `tests/test_parsing.py` maps
  hand-built Docling documents without models, and tests marked `docling` run the real
  models (CI caches them).
- The CI eval gate now measures retrieval on Docling's parse of the sample report.
