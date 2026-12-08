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

Uploads become background jobs. The worker runs stages in order: the vector stages
first, so questions can be answered with vector RAG while the slower graph is still
being built. Each stage emits `started`, `progress` and `completed` (or `failed`) events
to a Redis Stream for the run (see [ADR 0003](adr/0003-event-streams-per-run.md)).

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
