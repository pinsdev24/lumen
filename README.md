# Lumen

**A glass-box RAG engine.** Upload a PDF and watch every stage of the pipeline run live.
Lumen builds two indexes from the same document, a vector index and a knowledge graph,
then routes each question to vector RAG, GraphRAG, or both, and cites every claim back
to a highlighted passage.

> Status: **M1, live pipeline.** Upload a PDF and watch it get parsed, chunked two
> ways, embedded and indexed. Question answering lands in M2. See the [roadmap](#roadmap).

![Pipeline view of an uploaded PDF](docs/images/pipeline-view.png)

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

Drop a PDF on the home page to watch each stage stream live, then browse its chunks
under both strategies. From the command line:

```bash
curl -F "file=@paper.pdf" http://localhost:8000/api/documents
```

`make help` lists every command.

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
| Models | Ollama by default; Claude or OpenAI-compatible by env var |
| Frontend | Next.js, TypeScript, urql, GraphQL Codegen, Tailwind |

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
| M4 Router and evals | Router, fusion, compare mode, per-strategy evals | README shows where each strategy wins |
| M5 Ship | Cost-capped demo mode, deploy, video | Public demo link |

## License

[MIT](LICENSE)
