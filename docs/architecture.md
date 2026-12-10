# Architecture

Lumen is one ingestion pipeline that builds two indexes, and one query path that picks
between them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/architecture-dark.svg">
  <img alt="Lumen system architecture: the Next.js web app talks GraphQL to a FastAPI API; the API queues jobs on Redis and relays events from Redis Streams; an arq worker runs ingestion and answer jobs, reads and writes Postgres with pgvector and Neo4j, and calls the models; traces go to Jaeger" src="images/architecture.svg">
</picture>

The ingestion stages in order:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/ingestion-dark.svg">
  <img alt="Ingestion stages" src="images/ingestion.svg">
</picture>

## Ingestion

`POST /api/documents` stores the PDF under its SHA-256 (the same file uploaded twice is
one document) and queues a pipeline run. The worker runs the stages in order, vector
stages first, so questions can be answered with vector RAG while the slower graph is
still being built.

| Stage | What it does | Output shown live |
| --- | --- | --- |
| Parse | Docling layout and table models, OCR off: headings, tables as Markdown, figures, no page headers or footers; pdfplumber with `PDF_PARSER=pdfplumber` ([ADR 0014](adr/0014-docling-parsing.md)) | pages, blocks, tables, figures, outline |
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

```mermaid
flowchart LR
    q["question"] --> e["embed"]
    e --> d["dense: pgvector cosine (HNSW)"]
    q --> k["keyword: ts_rank_cd over tsvector"]
    d --> rrf["RRF (k = 60)"]
    k --> rrf
    rrf --> rr["cross-encoder rerank"]
    rr -- "top k" --> p["numbered passages"]
    p --> llm["LLM (streamed)"]
    llm --> a["answer with [n] citations"]
    a --> c["citation check: each [n] maps<br/>to a passage, others are flagged"]
```

| Event | Carries |
| --- | --- |
| `STATUS` | the step that started (choosing a strategy, searching, writing) |
| `ROUTED` | the mode the router picked, its reason and signals (auto mode only) |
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

```mermaid
flowchart LR
    subgraph local ["GRAPH_LOCAL"]
        direction LR
        l1["embed question"] --> l2["Neo4j vector index:<br/>nearest entities (seeds)"]
        l2 --> l3["strongest relations,<br/>neighbours, their communities"]
        l3 --> l4["chunks scored by seed<br/>similarity + relation weight"]
    end
    subgraph global ["GRAPH_GLOBAL"]
        direction LR
        g1["map: scored points from each<br/>theme's report (concurrent)"] --> g2["best points as notes,<br/>chunks behind the best themes"]
    end
    l4 --> both["numbered passages + graph notes<br/>(notes not citable)"]
    g2 --> both
    both --> llm["LLM"] --> cit["checked [n] citations"]
```

The entities, relations and communities used are stored as the question's `answerPath`
and drawn under the answer. The `Document.graph` field exposes the graph over GraphQL
with nested `relations`, `communities` and `sourceChunks`, so the explorer loads an
entity and its neighbourhood in one query.

### Routing, fusion and compare

`askQuestion` defaults to `AUTO`. Before retrieval the router picks a mode and stores
its choice as the question's `route`, which the Ask tab shows above the answer:

```mermaid
flowchart LR
    q["question"] --> s["signals: theme words, multi-hop words,<br/>fact words, graph entity names"]
    s --> m["model classifies: fact, multi_hop,<br/>theme or mixed, with a one-line reason"]
    m -- "model fails or<br/>ROUTER_METHOD=rules" --> r["rules classify"]
    m --> mode["mode, emitted as a ROUTED event"]
    r --> mode
```

| Question shape | Mode |
| --- | --- |
| A specific fact or passage | `VECTOR` |
| Connections between named things (multi-hop) | `GRAPH_LOCAL` |
| Themes across the whole document | `GRAPH_GLOBAL` |
| Unclear or mixed | `FUSED` |

Without a ready graph the router picks `VECTOR` without a model call and marks the
route as downgraded. Picking a mode by hand skips the router (`method: user`).

`FUSED` runs hybrid vector retrieval and graph local retrieval concurrently and merges the
two passage lists with RRF; each candidate keeps its rank in both lists so the inspector
can show where it came from. `compareQuestion` asks the same question in 2 to 4 modes,
one job each, linked by a `comparisonId`; the Compare tab shows the answers side by side
with time to first token, retrieval and total time, token usage, citations and how many
passages each answer shares with the others.
Reasoning: [ADR 0009](adr/0009-router-fusion-and-compare.md).

### Evals

`make eval` runs an eval set (YAML: a document plus questions with evidence phrases and
key points) through every mode and writes a JSON and a Markdown report to
`backend/evals/results/`:

- **Retrieval:** recall@k and MRR, where a passage counts when it contains an evidence
  phrase.
- **Answers:** faithfulness (share of claims supported by the cited passages) and
  coverage (share of key points covered), graded by the configured model.
- **Router:** accuracy against each question's expected type, and the gap between the
  routed mode and the best mode per question.

CI runs the vector retrieval part on the sample report with a local embedding model
(fastembed) and fails if it drops below `backend/evals/thresholds.yaml`.
Reasoning: [ADR 0010](adr/0010-evals-and-quality-gate.md). Results and how to read them:
[evals.md](evals.md).

### Tracing

With `OTEL_EXPORTER_OTLP_ENDPOINT` set, the API and the worker export OpenTelemetry
spans: `pipeline_run` with one `stage.*` span per stage, and `answer_question` with
`route`, `retrieve` (and `retrieve.vector` / `retrieve.graph_local` running in parallel
for fused) and `generate`, which carries `gen_ai.*` attributes for the model and token
usage. `make up-observability` starts Jaeger on port 16686.
Reasoning: [ADR 0011](adr/0011-tracing.md).

## The static demo

The public demo has no backend. `make demo-snapshot` (`app/demo/snapshot.py`) drives a
running stack through the same GraphQL operations the frontend sends, read from its
generated `gql.ts`: it indexes the documents in `samples/demo.yaml`, asks the questions,
records each answer's events with their arrival times, then stores every query response
the UI needs (graph, entities, chunks, runs, questions) in
`frontend/public/demo/snapshot.json`, next to copies of the PDFs.

`npm run build:demo` sets `NEXT_PUBLIC_DEMO=1`: the urql client swaps its HTTP and
WebSocket exchanges for `src/lib/demo/exchange.ts`, which answers queries from the
snapshot and replays subscriptions on a timer, and `next.config.ts` switches to a static
export under `/lumen`. The rest of the UI is the same code, with recorded questions in
place of the question box. See ADR 0013.

## Where things live

| Concern | Backend module | Frontend feature |
| --- | --- | --- |
| Upload and PDF storage | `app/api/rest.py`, `app/services/storage.py` | `features/upload` |
| Pipeline runner and events | `app/workers/pipeline.py`, `app/pipeline/publisher.py` | `features/pipeline-view` |
| Parsing and chunking | `app/pipeline/parsing.py`, `app/pipeline/chunking.py` | `features/chunks` |
| Vector retrieval | `app/retrieval/` | `features/ask/RetrievalInspector.tsx` |
| Knowledge graph | `app/graph/` (`extraction`, `resolution`, `communities`, `store`, `search`) | `features/graph`, `features/ask/AnswerPath.tsx` |
| Router | `app/router/router.py` | `features/ask/RouteCard.tsx` |
| Answering | `app/generation/answer.py`, `app/generation/prompt.py` | `features/ask` |
| Compare | `app/services/questions.py` (`compare`) | `features/compare` |
| Evals | `app/evals/`, `evals/` | |
| Tracing | `app/observability.py` | |
| Static demo | `app/demo/` | `lib/demo`, `features/demo` |

Every backend package starts with a docstring that explains its part of the flow.

## Decisions

The reasoning behind each major choice is in an [architecture decision record](adr/README.md).
