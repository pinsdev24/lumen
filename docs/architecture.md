# Architecture

Lumen is one ingestion pipeline that builds two indexes, and one query path that picks
between them.

```
 Browser (Next.js) ── GraphQL: queries, mutations, subscriptions ──▶ API (FastAPI + Strawberry)
                                                                      │  enqueue        ▲ events
                                                                      ▼                 │
                                                          Redis (arq queue + event streams)
                                                                      │  job            ▲ events
                                                                      ▼                 │
                                                          Pipeline worker (arq)
                       parse → chunk → embed → index → extract graph → resolve → communities → summarize
                                        │                         │
                                        ▼                         ▼
                              Postgres + pgvector             Neo4j
                       documents, chunks, vectors,     entities, relations,
                       full-text, runs, events         communities (cite chunk ids)
```

## Ingestion

`POST /api/documents` stores the PDF under its SHA-256 (the same file uploaded twice is
one document) and queues a pipeline run. The worker runs the stages in order, vector
stages first, so questions can be answered with vector RAG while the slower graph is
still being built.

| Stage | What it does | Output shown live |
| --- | --- | --- |
| Parse | pdfplumber words → lines → blocks, headings by font size ([ADR 0006](adr/0006-pdf-parsing.md)) | pages, blocks, outline |
| Chunk | Fixed-size windows with overlap, and structure-aware chunks per section with their heading path | counts and token sizes per strategy |
| Embed | Embeds `heading path + text` per chunk, in batches | vectors, model, dimensions |
| Index | Refreshes planner statistics for the HNSW and GIN indexes | searchable chunks |
| Graph stages | Skipped until M3 | reason |

Each stage emits `started`, `progress` and `completed` (or `failed`) events to a Redis
Stream for the run ([ADR 0003](adr/0003-event-streams-per-run.md)) and to the
`stage_events` table. The browser follows a live run over the `runEvents` subscription
and replays a finished one from `run.events`; both fold events through the same reducer.

## Questions (from M2)

The router classifies each question and picks:

| Question shape | Strategy |
| --- | --- |
| A specific fact or passage | Vector: dense + keyword, RRF fusion, cross-encoder rerank |
| Connections between named things (multi-hop) | Graph local: entities, neighbourhood, source chunks |
| Themes across the whole document | Graph global: map-reduce over community summaries |
| Unclear or mixed | Both, fused before generation |

Every answer cites chunks, and every candidate's scores are recorded for the inspector.

## Decisions

See [docs/adr](adr/) for the reasoning behind each major choice.
