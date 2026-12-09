# Lumen

**A glass-box RAG engine.** Upload a PDF and watch every stage of the pipeline run live.
Lumen builds two indexes from the same document, a vector index and a knowledge graph,
then routes each question to vector RAG, GraphRAG, or both, and cites every claim back
to a highlighted passage in the PDF.

[![CI](https://github.com/pinsdev24/lumen/actions/workflows/ci.yml/badge.svg)](https://github.com/pinsdev24/lumen/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/graph-explorer-dark.png">
  <img alt="The knowledge graph explorer with one community selected and its report alongside" src="docs/images/graph-explorer.png">
</picture>

- **Two retrieval engines over one document.** Hybrid vector search (pgvector + full-text,
  fused with RRF, reranked by a cross-encoder) and an in-house GraphRAG (entity
  extraction, entity resolution, Leiden communities, local and global search on Neo4j).
- **A router per question.** Specific facts go to vector search, questions that connect
  named things go to graph local search, questions about the whole document go to graph
  global search, and anything unclear gets both, fused. The UI shows why.
- **Nothing hidden.** Every pipeline stage streams its progress and output. Every answer
  shows the passages it used, the score each one got at each retrieval step, the path it
  took through the graph, and how long each step took.
- **Measured, not claimed.** An eval suite scores each strategy on tagged questions, and
  CI fails if retrieval quality drops.
- **Runs locally for free.** `docker compose` and Ollama, no API key. Claude or any
  OpenAI-compatible model is one environment variable away.

## Live demo

**[prestilienpindoh.me/lumen](https://prestilienpindoh.me/lumen)** is a recorded demo: the
real UI, replaying two sample documents that were indexed and questioned with a local
model (qwen3:4b on a MacBook Air). Watch the pipeline run, open the knowledge graph, and
replay the recorded questions to see the router pick a strategy and the answer stream in
at the speed it was written, with every citation opening its passage in the PDF. There is
no server behind it, so it costs nothing and you cannot ask your own questions there:
[run it locally](#quick-start) for that, which is free too.

## Why two retrieval strategies

Vector RAG is strong on specific, detailed questions. GraphRAG is strong on multi-hop
questions and themes that span a whole document
([Han et al., 2025](https://arxiv.org/abs/2502.11371)). Lumen runs both, picks per
question, and shows the trade-off in a side-by-side compare mode with measured scores.

| Question | Example | Strategy |
| --- | --- | --- |
| A specific fact | "What did the restoration cost?" | Vector |
| How named things connect | "How is the chair connected to the sensor grant?" | Graph: local |
| Themes across the document | "What are the main risks?" | Graph: global |
| Unclear or mixed | "Why did he step back, and what happened next?" | Fused |

## A tour

**Ask.** The router picks a strategy and says why. The answer streams in with numbered
citations; clicking one opens its passage, highlighted, in the PDF. The retrieval
inspector below shows every candidate with its vector, keyword, fused and rerank scores,
including the ones that were not used.

![A vector answer with its routing decision, citations, the cited passage highlighted in the PDF, and the retrieval inspector](docs/images/ask-answer.png)

**Graph answers** draw the part of the knowledge graph they used: the entities found from
the question, the relations walked, and the community reports read.

![A graph local answer with its path through the knowledge graph](docs/images/ask-answer-path.png)

**Compare** answers one question with up to four strategies side by side and measures
time to first token, retrieval time, tokens, citations and shared passages.

![One question answered by vector, graph global and fused retrieval side by side](docs/images/compare.png)

**Pipeline** shows each ingestion stage as it runs, then replays the recorded run: the
outline found by the parser, both chunking strategies, every entity merge, the
communities and their reports.

![The pipeline view: vector index stages on the left, knowledge graph stages on the right](docs/images/pipeline-view.png)

## Architecture

The API takes uploads and questions and relays live events. A worker does the work:
ingestion jobs build both indexes, answer jobs route, retrieve and generate. Every step
publishes events to a Redis Stream that the browser follows over a GraphQL subscription.

```mermaid
flowchart LR
    browser["Browser<br/>Next.js, urql, pdf.js"]
    api["API<br/>FastAPI + Strawberry GraphQL"]
    redis[("Redis<br/>arq job queue<br/>event stream per run and question")]
    worker["Worker<br/>arq: pipeline and answer jobs"]
    pg[("Postgres 16 + pgvector<br/>documents, chunks, vectors,<br/>full-text, runs, questions")]
    neo[("Neo4j 5<br/>entities, relations,<br/>communities, entity vectors")]
    llm["Models<br/>Ollama by default,<br/>Claude or OpenAI-compatible"]

    browser -- "queries, mutations (HTTP)<br/>subscriptions (WebSocket)" --> api
    browser -- "PDF upload and download (REST)" --> api
    api -- "enqueue jobs" --> redis
    redis -- "jobs" --> worker
    worker -- "events" --> redis
    redis -- "events" --> api
    api -- "reads" --> pg
    api -- "reads" --> neo
    worker -- "chunks, vectors, answers" --> pg
    worker -- "knowledge graph" --> neo
    worker -- "embed, extract, answer" --> llm
```

### Ingestion: one PDF, two indexes

Vector stages run first, so the document answers vector questions while the slower graph
is still being built.

```mermaid
flowchart LR
    pdf["PDF<br/>stored by SHA-256"] --> parse["Parse<br/>blocks, headings,<br/>page boxes"]
    parse --> chunk["Chunk<br/>fixed windows and<br/>structure-aware sections"]

    subgraph vector ["Vector index (Postgres)"]
        direction LR
        embed["Embed<br/>heading path + text"] --> index["Index<br/>HNSW + GIN"]
    end

    subgraph kg ["Knowledge graph (Neo4j)"]
        direction LR
        extract["Extract<br/>entities and relations<br/>per chunk"] --> resolve["Resolve<br/>merge duplicate<br/>entities"]
        resolve --> communities["Communities<br/>Leiden, two levels"]
        communities --> summarize["Summarize<br/>a report per<br/>community"]
    end

    chunk --> embed
    index -- "document ready:<br/>vector answers work" --> extract
    summarize --> ready["graph ready:<br/>graph answers work"]
```

### Answering: route, retrieve, generate

```mermaid
flowchart TD
    q["Question"] --> mode{"Mode?"}
    mode -- "Auto" --> router["Router<br/>wording signals + entity names from the graph,<br/>then a small model call; rules as fallback"]
    mode -- "chosen by the reader" --> retrieve
    router -- "fact" --> V["Vector"]
    router -- "multi-hop" --> L["Graph: local"]
    router -- "theme" --> G["Graph: global"]
    router -- "mixed or unsure" --> F["Fused"]
    V --> retrieve["Numbered passages<br/>(Postgres chunks, whatever the strategy)"]
    L --> retrieve
    G --> retrieve
    F --> retrieve
    retrieve --> gen["LLM, streamed token by token"]
    gen --> check["Citation check<br/>each [n] must match a passage"]
    check --> answer["Answer with citations,<br/>scores, path and timings stored"]
```

### Vector RAG and GraphRAG side by side

All four strategies end in the same place: numbered chunks from Postgres. That is why
citations, PDF highlights, the inspector, compare mode and the evals work the same way
for every strategy.

```mermaid
flowchart TB
    q["Question"]

    subgraph V ["Vector: hybrid search"]
        direction TB
        v1["Dense: pgvector cosine<br/>+ keyword: Postgres full-text"] --> v2["RRF fusion, k = 60"]
        v2 --> v3["Cross-encoder rerank"]
    end

    subgraph L ["Graph: local search"]
        direction TB
        l1["Nearest entities<br/>(Neo4j vector index)"] --> l2["Strongest relations,<br/>neighbours, communities"]
        l2 --> l3["Chunks that mention them"]
    end

    subgraph G ["Graph: global search"]
        direction TB
        g1["Top-level community reports"] --> g2["Map: the model scores<br/>each report's points"]
        g2 --> g3["Reduce: best points as notes,<br/>chunks behind the best communities"]
    end

    q --> v1
    q --> l1
    q --> g1
    v3 --> F["Fused: both lists<br/>merged with RRF"]
    l3 --> F
    v3 --> P["Numbered passages (Postgres chunks)<br/>same prompt, citations and highlights"]
    l3 --> P
    g3 --> P
    F --> P
```

| Layer | Choice | Why |
| --- | --- | --- |
| API | FastAPI, Strawberry GraphQL | Nested graph queries and live subscriptions ([ADR 0002](docs/adr/0002-graphql-with-subscriptions.md)) |
| Jobs and events | arq on Redis, a Redis Stream per run | A late or reconnecting browser still gets every event ([ADR 0003](docs/adr/0003-event-streams-per-run.md)) |
| Storage | Postgres 16 + pgvector + full-text, Neo4j 5 | One store per shape of data ([ADR 0001](docs/adr/0001-postgres-and-neo4j.md)) |
| Retrieval | Dense + keyword, RRF, fastembed cross-encoder (ONNX) | Hybrid recall, precise ranking, small image ([ADR 0007](docs/adr/0007-hybrid-retrieval-and-cited-answers.md)) |
| GraphRAG | Built in-house, Leiden via networkx | Every step visible and permissively licensed ([ADR 0004](docs/adr/0004-graphrag-built-in-house.md), [ADR 0008](docs/adr/0008-graphrag-pipeline-and-search.md)) |
| Models | Ollama by default; Claude or OpenAI-compatible by env var | Free to run, easy to upgrade ([ADR 0005](docs/adr/0005-local-models-by-default.md)) |
| Observability | OpenTelemetry, Jaeger | One trace per answer and per run ([ADR 0011](docs/adr/0011-tracing.md)) |
| Frontend | Next.js, TypeScript, urql, GraphQL Codegen, Tailwind, pdf.js, d3 | Typed end to end from the schema ([ADR 0012](docs/adr/0012-ui-design-system.md)) |

More detail, including every event the browser receives, is in
[docs/architecture.md](docs/architecture.md). Each significant decision has an
[architecture decision record](docs/adr/).

## Quick start

Requirements: Docker with Compose v2. Nothing else, and no API key.

```bash
git clone https://github.com/pinsdev24/lumen && cd lumen
cp .env.example .env      # optional, every value has a default
make up                   # builds and starts the stack
make models               # pulls the local models into Ollama, once (a few GB)
```

| What | Where |
| --- | --- |
| Web app | http://localhost:3000 |
| GraphQL API and playground | http://localhost:8000/graphql |
| Neo4j Browser | http://localhost:7474 |

Drop a PDF on the home page, or use the sample in [`samples/`](samples/). You can ask
questions as soon as the vector stages finish. From the command line:

```bash
curl -F "file=@paper.pdf" http://localhost:8000/api/documents
```

To answer with Claude instead of the local model, set `LLM_PROVIDER=anthropic` and
`ANTHROPIC_API_KEY` in `.env` (any OpenAI-compatible server works too, see
[`.env.example`](.env.example)). `make help` lists every command.

<details>
<summary><strong>Using Ollama installed on your machine (faster on a Mac)</strong></summary>

Docker on a Mac can't use the Apple GPU, so the Ollama container runs on the CPU. If you
have [Ollama](https://ollama.com/download) installed natively, Lumen can use it instead:

```bash
export LUMEN_OLLAMA=host   # add to ~/.zshrc to make it the default
make up                    # the ollama container is not started
make models                # runs `ollama pull` on your machine
make eval                  # the eval also uses it
```

The containers reach it at `http://host.docker.internal:11434` (`make check-ollama` tests
that it is running). Each command also takes the setting inline, as in
`make up LUMEN_OLLAMA=host`. Both use port 11434, so run `make down` and stop one Ollama
before starting the other. Model names come from `OLLAMA_CHAT_MODEL` and
`OLLAMA_EMBED_MODEL` in `.env`.

Models are stored wherever your Ollama server keeps them, so a custom `OLLAMA_MODELS`
location (an external disk, for example) works as is. The Ollama Mac app doesn't read
`~/.zshrc`, though: either start the server from a terminal with `ollama serve`, or give the
app the variable with `launchctl setenv OLLAMA_MODELS "$OLLAMA_MODELS"` and restart it
([Ollama FAQ](https://docs.ollama.com/faq)). On Linux, Ollama must listen on more than
localhost for containers to reach it (`OLLAMA_HOST=0.0.0.0`).

</details>

## Measuring each strategy

`make eval` asks 24 tagged questions (specific facts, multi-hop links, whole-document
themes) about an [original sample report](samples/src/saltmarsh-annual-report.md) in
every strategy, and scores retrieval (evidence recall@k, MRR), answers (faithfulness and
key-point coverage, graded by a judge model) and the router. One run on a MacBook Air M1,
with qwen3:4b as both the answer model and the judge:

| Strategy | Evidence recall@6 | MRR | Faithfulness | Key-point coverage | Median latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Auto (router) | 80% | **0.88** | 98% | 71% | 88 s |
| Vector | 85% | 0.86 | **100%** | 78% | **69 s** |
| Graph: local | 71% | 0.66 | 96% | 75% | 93 s |
| Graph: global | 57% | 0.55 | 75% | 58% | 192 s |
| Fused | **86%** | 0.79 | **100%** | **82%** | 83 s |

- **Fused is the best single strategy**, and vector is close behind and the fastest.
- **Each graph mode wins where it was designed to.** Graph local has the best multi-hop
  coverage (83% against 75% for vector); graph global ties fused on theme questions but is
  weak on facts.
- **The router has room to grow.** After it was changed to hedge to fused when unsure,
  96% of questions go to the strategy expected for their type (up from 79%), and Auto's
  retrieval MRR (0.89) is now the best of any strategy.

The full analysis, the scores per question type, what changed after the router update and
the caveats of a single run with a 4B judge are in [docs/evals.md](docs/evals.md). CI runs
the retrieval part on every pull request and fails below
[`evals/thresholds.yaml`](backend/evals/thresholds.yaml).

## Tracing

`make up-observability` adds Jaeger and turns on OpenTelemetry: every answer is one trace
(route, retrieval, generation, with timings, mode, router decision and token counts) and
every pipeline run another, with a span per stage. Open http://localhost:16686 and pick
`lumen-worker`.

![A fused answer's trace in Jaeger: vector and graph retrieval run in parallel before generation](docs/images/trace.png)

## Repository layout

```
backend/            Python 3.12, uv
  app/api/          GraphQL schema (Strawberry) and the REST upload route
  app/pipeline/     parse, chunk, embed, index, and the graph stages
  app/retrieval/    dense + keyword search, RRF, cross-encoder rerank
  app/graph/        extraction, entity resolution, communities, Neo4j store, graph search
  app/router/       per-question strategy choice
  app/generation/   prompts, streaming answers, citation checks
  app/providers/    Ollama, Claude, OpenAI-compatible, fastembed
  app/workers/      arq worker and pipeline runner
  app/evals/        eval runner, judge, metrics, reports
  app/demo/         recorder for the static demo snapshot
  evals/            eval sets, thresholds, results
frontend/           Next.js, TypeScript, urql; one folder per feature in src/features/
docs/               architecture, evals, ADRs, screenshots
samples/            the sample report (Markdown source and PDF)
schema.graphql      the exported GraphQL schema the frontend types are generated from
```

## Development

```bash
cd backend && uv sync && uv run pytest     # Python 3.12, uv
cd frontend && npm ci && npm run dev       # Node 22
make lint                                  # ruff, mypy, eslint, tsc
make schema                                # after changing the GraphQL schema
```

A backend test fails if [`schema.graphql`](schema.graphql) drifts from the code, and the
frontend generates its types from it. New tables need an Alembic migration; CI runs
`alembic check`.

### Recording the demo

To record it again after a UI change (about an hour, with the stack up and the models
pulled), then preview the static build:

```bash
make demo-snapshot     # writes frontend/public/demo (questions in samples/demo.yaml)
make demo-preview      # http://localhost:4000/lumen/
```

Answers recorded in the last 24 hours are reused from their event streams, so running it
again (after a UI change, say) takes minutes, not an hour. Indexed documents are reused
too; `make demo-snapshot DEMO_ARGS="--fresh saltmarsh-annual-report.pdf"` indexes one
again and asks its questions again. On an 8 GB machine, set `GRAPH_CONCURRENCY=1` in
`.env` and `OLLAMA_NUM_PARALLEL=1` for Ollama. If Postgres restarts mid-recording, the
recorder waits for it, and the run it cut short is marked failed rather than left running.
If a recording stops before the end, `make demo-snapshot DEMO_ARGS="--reuse-only"` builds
the demo from what was recorded, with no model call, and lists what it left out.
How it works: [ADR 0013](docs/adr/0013-static-recorded-demo.md).

## License

[MIT](LICENSE)
