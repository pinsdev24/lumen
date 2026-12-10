# Architecture decision records

One record per significant decision: the context, the options considered, what was chosen and
what it costs. New records copy [the template](0000-template.md).

| ADR | Decision |
| --- | --- |
| [0001](0001-postgres-and-neo4j.md) | Postgres for documents and vectors, Neo4j for the knowledge graph |
| [0002](0002-graphql-with-subscriptions.md) | GraphQL API with subscriptions over WebSocket |
| [0003](0003-event-streams-per-run.md) | Pipeline events on a Redis Stream per run |
| [0004](0004-graphrag-built-in-house.md) | Build GraphRAG in-house rather than wrap a library |
| [0005](0005-local-models-by-default.md) | Local models by default, hosted models by configuration |
| [0006](0006-pdf-parsing.md) | Parse PDFs with pdfplumber; keep Docling as a later option (superseded) |
| [0007](0007-hybrid-retrieval-and-cited-answers.md) | Hybrid retrieval with RRF and a cross-encoder, and checked citations |
| [0008](0008-graphrag-pipeline-and-search.md) | GraphRAG: extraction, resolution, communities, and graph search that cites chunks |
| [0009](0009-router-fusion-and-compare.md) | Route each question, fuse when unsure, and compare side by side |
| [0010](0010-evals-and-quality-gate.md) | Evaluate every strategy on tagged questions, and gate retrieval in CI |
| [0011](0011-tracing.md) | OpenTelemetry traces for answers and pipeline runs |
| [0012](0012-ui-design-system.md) | A small design system for the frontend |
| [0013](0013-static-recorded-demo.md) | A static, recorded public demo |
| [0014](0014-docling-parsing.md) | Parse PDFs with Docling, OCR off; keep pdfplumber as the light option |
