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
| Extract graph | One structured-output call per chunk: entities and relations ([ADR 0008](adr/0008-graphrag-pipeline-and-search.md)) | progress per chunk, counts, failures |
| Resolve entities | Merges mentions (name, acronym, spelling, embedding), writes the graph to Neo4j | entities, relations, every merge |
| Communities | Leiden (networkx) at two levels: fine communities and coarse themes | community sizes per level |
| Summarize | A report (title, summary, findings) per community, themes first, capped | reports written |

The graph stages are skipped, with a reason, when `GRAPH_ENABLED=false` or no chat model
is configured. The document is marked ready after indexing; its separate `graphStatus`
(pending, building, ready, failed, skipped) gates the graph answer modes.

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

### Graph answers

`askQuestion` takes a `mode`. Besides `VECTOR` (above) there are two graph modes, both
returning numbered Postgres chunks, so citations, highlights and the inspector work the
same way:

```
GRAPH_LOCAL:  question ─▶ embed ─▶ Neo4j vector index: nearest entities (seeds)
                                    ─▶ strongest relations, neighbours, their communities
                                    ─▶ chunks scored by seed similarity + relation weight
GRAPH_GLOBAL: question ─▶ map: scored points from each theme's report (concurrent)
                                    ─▶ best points as notes, chunks behind the best themes
both:         numbered passages + graph notes (not citable) ─▶ LLM ─▶ checked [n] citations
```

The entities, relations and communities used are stored as the question's `answerPath`
and drawn under the answer. The `Document.graph` field exposes the graph over GraphQL
with nested `relations`, `communities` and `sourceChunks`, so the explorer loads an
entity and its neighbourhood in one query.

In M4 a router will pick per question between these paths:

| Question shape | Strategy |
| --- | --- |
| A specific fact or passage | Vector |
| Connections between named things (multi-hop) | Graph local |
| Themes across the whole document | Graph global |
| Unclear or mixed | Both, fused before generation |

## Decisions

See [docs/adr](adr/) for the reasoning behind each major choice.
