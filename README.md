# Lumen

**A glass-box RAG engine.** Upload a PDF and watch every stage of the pipeline run live.
Lumen builds two indexes from the same document, a vector index and a knowledge graph,
then routes each question to vector RAG, GraphRAG, or both, and cites every claim back
to a highlighted passage.

> Status: **M4, router and evals.** Upload a PDF and watch it get parsed, chunked,
> embedded, indexed and turned into a knowledge graph. Ask a question and a router picks
> vector RAG, graph local search, graph global search or a fusion of both, and says why.
> Every answer streams in with citations that open the exact passage in the PDF. Compare
> mode runs the strategies side by side, and an eval suite measures each one on tagged
> questions. A cost-capped public demo lands in M5. See the [roadmap](#roadmap).

![The knowledge graph explorer with a community selected](docs/images/graph-explorer.png)

## Why two retrieval strategies

Vector RAG is strong on specific, detailed questions. GraphRAG is strong on multi-hop
questions and themes that span a whole document
([Han et al., 2025](https://arxiv.org/abs/2502.11371)). Lumen runs both, picks per
question, and shows the trade-off in a side-by-side compare mode with measured scores.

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

Drop a PDF on the home page to watch each stage stream live. Vector stages finish first,
so you can ask questions while the graph is still being built. In the **Ask** tab the
default mode is **Auto**: the router reads the question and picks **Vector** for specific
facts, **Graph: local** for how named things connect, **Graph: global** for themes across
the document, or **Fused** (vector and graph passages merged) when the question is
mixed. You can also pick a mode yourself. Click a citation to see its passage highlighted
in the PDF, and read the router's reason, the retrieval inspector and, for graph answers,
the answer path to see why each passage was used. **Compare** answers one question with
up to four strategies side by side and measures them. **Graph** explores the entities,
relations and communities, **Pipeline** replays the ingestion run and **Chunks** browses
both chunking strategies.

To answer with Claude instead of the local model, set `LLM_PROVIDER=anthropic` and
`ANTHROPIC_API_KEY` in `.env` (any OpenAI-compatible server works too, see
[`.env.example`](.env.example)).

![One question answered by three strategies side by side, with the router's reason and measured differences](docs/images/compare.png)

![A graph local answer with its path through the graph and the cited passage](docs/images/ask-answer-path.png)

![Pipeline view of an uploaded PDF](docs/images/pipeline-view.png)

From the command line:

```bash
curl -F "file=@paper.pdf" http://localhost:8000/api/documents
```

`make help` lists every command.

## Measuring each strategy

`make eval` asks 24 questions about a sample document in every strategy (Auto, Vector,
Graph: local, Graph: global, Fused) and scores them. The questions are tagged as specific
facts, multi-hop links or whole-document themes, and each lists the exact evidence
phrases a good set of passages contains and the key points a complete answer makes.
The sample is an original text written for Lumen
([`samples/`](samples/src/saltmarsh-annual-report.md)), so the evidence is exact and the
licence is the project's own.

| Metric | What it measures |
| --- | --- |
| Evidence recall@k, MRR | Did retrieval find the passages that hold the answer, and how high? Deterministic. |
| Faithfulness | Share of the answer's claims that its passages support (graded by a judge model). |
| Key-point coverage | Share of the expected key points the answer makes (judge model). |
| Router accuracy | How often Auto picks the strategy expected for the question type, and how close it gets to the best strategy per question. |
| Latency, tokens | The cost of each strategy. |

```bash
make up && make models    # once
make eval                 # writes backend/evals/results/saltmarsh.{md,json}
```

It runs on the local models at no cost (expect about an hour on a laptop CPU, much less
with a GPU; `make eval EVAL_ARGS="--strategies auto,vector --no-judge"` runs a subset).
CI runs a retrieval-only version of it with CPU embeddings on every pull request and
fails if vector retrieval drops below [`evals/thresholds.yaml`](backend/evals/thresholds.yaml)
(`make eval-gate` locally). Design: [ADR 0010](docs/adr/0010-evals-and-quality-gate.md).

The CI baseline already shows the gap the graph modes are meant to close. Vector search
finds facts and most multi-hop evidence, and misses a third of the evidence for theme
questions:

| Vector retrieval (CI baseline) | Fact | Multi-hop | Theme | All |
| --- | ---: | ---: | ---: | ---: |
| Evidence recall@6 | 100% | 94% | 68% | 87% |
| MRR | 1.00 | 1.00 | 0.60 | 0.87 |

## Tracing

`make up-observability` adds Jaeger and turns on OpenTelemetry: every answer is one trace
(route, retrieval, generation, with timings, mode, router decision and token counts) and
every pipeline run another, with a span per stage. Open http://localhost:16686 and pick
`lumen-worker`.

![A fused answer's trace in Jaeger: vector and graph retrieval run in parallel before generation](docs/images/trace.png)

## Architecture

```
Next.js ──GraphQL──▶ FastAPI + Strawberry ──▶ Redis (arq jobs + event streams) ──▶ worker
                          │                                                    │
                          └──▶ Postgres + pgvector  ◀──── chunks, vectors ─────┤
                          └──▶ Neo4j                ◀──── knowledge graph ─────┘
```

Details in [docs/architecture.md](docs/architecture.md); reasoning in
[docs/adr](docs/adr/).

| Layer | Choice |
| --- | --- |
| API | FastAPI, Strawberry GraphQL (subscriptions over WebSocket) |
| Jobs | arq on Redis, one event stream per run |
| Storage | Postgres 16 + pgvector + full-text; Neo4j 5 for the graph |
| Retrieval | Dense + keyword, RRF, fastembed cross-encoder (ONNX) |
| Models | Ollama by default; Claude or OpenAI-compatible by env var |
| Frontend | Next.js, TypeScript, urql, GraphQL Codegen, Tailwind, pdf.js |

## Development

```bash
cd backend && uv sync && uv run pytest     # Python 3.12, uv
cd frontend && npm ci && npm run dev       # Node 22
make lint                                  # ruff, mypy, eslint, tsc
make schema                                # after changing the GraphQL schema
```

The GraphQL schema is exported to [`schema.graphql`](schema.graphql). A backend test
fails if it drifts from the code, and the frontend generates its types from it.

## Roadmap

| Milestone | Delivers | Gate |
| --- | --- | --- |
| M0 Foundations | Monorepo, compose stack, CI, GraphQL and DB schema | `make up` runs every service |
| M1 Live pipeline | Parse, chunk, embed, index; live pipeline view | Upload a PDF and watch every stage |
| M2 Vector RAG | Hybrid search, RRF, reranker, streaming cited answers | Citations open the right passage |
| M3 GraphRAG | Extraction, entity resolution, Leiden, local and global search | Graph explorer shows the answer path |
| M4 Router and evals | Router, fusion, compare mode, per-strategy evals, OpenTelemetry traces | README shows where each strategy wins |
| M5 Ship | Cost-capped demo mode, deploy, video | Public demo link |

## License

[MIT](LICENSE)
