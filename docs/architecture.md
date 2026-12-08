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

## Questions

`askQuestion` stores the question and queues an `answer_question` job. The worker
publishes the question's events to its own Redis Stream, which the browser follows over
the `questionEvents` subscription.

```
question ─▶ embed ─┬─▶ dense: pgvector cosine (HNSW)      ─┐
                   └─▶ keyword: ts_rank_cd over tsvector  ─┴─▶ RRF (k = 60) ─▶ cross-encoder rerank
                                                                                   │ top k
                   answer with [n] citations ◀── LLM (streamed) ◀── numbered passages
                          │
                          └─▶ citation check: each [n] maps to a passage, others are flagged
```

| Event | Carries |
| --- | --- |
| `STATUS` | the step that started (searching, writing) |
| `RETRIEVAL` | every candidate with its dense, keyword, fused and rerank scores |
| `TOKEN` | a piece of the answer (batched every 50 ms) |
| `ANSWERED` / `FAILED` | final answer, checked citations, timings, token usage, or the error |

On `RETRIEVAL`, `ANSWERED` and `FAILED` the event's `question` field resolves the stored
question, so the browser receives typed candidates without a second request. Clicking a
citation opens its page in the PDF viewer (pdf.js) with the chunk's boxes highlighted.
Reasoning: [ADR 0007](adr/0007-hybrid-retrieval-and-cited-answers.md).

From M3 a router will pick per question between this path and GraphRAG:

| Question shape | Strategy |
| --- | --- |
| A specific fact or passage | Vector (above) |
| Connections between named things (multi-hop) | Graph local: entities, neighbourhood, source chunks |
| Themes across the whole document | Graph global: map-reduce over community summaries |
| Unclear or mixed | Both, fused before generation |

## Decisions

See [docs/adr](adr/) for the reasoning behind each major choice.
