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
> questions. A static recorded demo ships with M5 (see [Live demo](#live-demo)). See the
> [roadmap](#roadmap).

![The knowledge graph explorer with a community selected](docs/images/graph-explorer.png)

## Live demo

**[prestilienpindoh.me/lumen](https://prestilienpindoh.me/lumen)** is a recorded demo: the
real UI, replaying two sample documents that were indexed and questioned with a local
model (qwen3:4b on a MacBook Air). Watch the pipeline run, open the knowledge graph, and
replay the recorded questions to see the router pick a strategy and the answer stream in
at the speed it was written, with every citation opening its passage in the PDF. There is
no server behind it, so it costs nothing and you cannot ask your own questions there:
[run it locally](#quick-start) for that, which is free too.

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

### Ollama installed on your machine (faster on a Mac)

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
before starting the other. Model names come from
`OLLAMA_CHAT_MODEL` and `OLLAMA_EMBED_MODEL` in `.env`.

Models are stored wherever your Ollama server keeps them, so a custom `OLLAMA_MODELS`
location (an external disk, for example) works as is. The Ollama Mac app doesn't read
`~/.zshrc`, though: either start the server from a terminal with `ollama serve`, or give the
app the variable with `launchctl setenv OLLAMA_MODELS "$OLLAMA_MODELS"` and restart it
([Ollama FAQ](https://docs.ollama.com/faq)). On Linux, Ollama must listen on more than
localhost for containers to reach it (`OLLAMA_HOST=0.0.0.0`).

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
make up && make models    # once (LUMEN_OLLAMA=host to use Ollama on your machine)
make eval                 # every strategy: backend/evals/results/saltmarsh.{md,json}
make eval-auto            # Auto only, next to the other strategies from the last full run
make eval-router          # routing only, with projected scores: a minute or two
```

It runs on the local models at no cost, but slowly: the full run (120 answers plus their
grading) took more than six hours on a MacBook Air M1. After a router change,
`make eval-auto` answers only the 24 Auto questions (about a fifth of the time) and
reuses the indexed document and graph. Its report puts the new Auto scores next to the
other strategies from the last full run. `make eval-router` only routes the questions.
Each one gets the scores that the last full run measured for the strategy the router now
picks. This is an estimate, but it shows within a minute or two whether a change helps.
`make eval-router EVAL_SET=evals/sets/saltmarsh-heldout.yaml` routes 18 held-out questions
that were not used to tune the router. Partial runs write their own files
(`saltmarsh-auto.md`, `saltmarsh-router.md`), so the full run stays as the baseline.
CI runs a retrieval-only version on every pull request and fails if vector
retrieval drops below [`evals/thresholds.yaml`](backend/evals/thresholds.yaml)
(`make eval-gate` locally). Design: [ADR 0010](docs/adr/0010-evals-and-quality-gate.md).

### Results

These scores come from one run on a MacBook Air M1, with qwen3:4b as both the answer model
and the judge, nomic-embed-text embeddings, and Ollama running natively. The full report is
in [`backend/evals/results/saltmarsh.md`](backend/evals/results/saltmarsh.md).

| Strategy | Evidence recall@6 | MRR | Faithfulness | Key-point coverage | Median latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Auto (router) | 80% | **0.88** | 98% | 71% | 88 s |
| Vector | 85% | 0.86 | **100%** | 78% | **69 s** |
| Graph: local | 71% | 0.66 | 96% | 75% | 93 s |
| Graph: global | 57% | 0.55 | 75% | 58% | 192 s |
| Fused | **86%** | 0.79 | **100%** | **82%** | 83 s |

Key-point coverage by question type:

| Strategy | Fact | Multi-hop | Theme |
| --- | ---: | ---: | ---: |
| Auto (router) | **100%** | 46% | 68% |
| Vector | **100%** | 75% | 60% |
| Graph: local | 75% | **83%** | 68% |
| Graph: global | 38% | 67% | **71%** |
| Fused | **100%** | 76% | **71%** |

How to read these numbers:

- **Fused is the best single strategy.** It has the highest recall and coverage, and its
  faithfulness is 100%. Vector is close behind and is the fastest.
- **Each graph mode wins where it was designed to.** Graph local has the best multi-hop
  coverage (83% against 75% for vector). Graph global has the best MRR on theme questions
  (0.72) and ties fused for theme coverage. On fact questions graph global is weak: 38%
  coverage, and many unsupported claims, because a theme summary is no substitute for the
  passage that holds a figure. It is also the slowest mode.
- **The router is useful but not yet better than always using fused.** It picked the
  expected strategy for 79% of the questions: every fact question, 5 of 8 multi-hop
  questions and 6 of 8 theme questions. A perfect router (fact → vector, multi-hop → graph
  local, theme → graph global) would reach 85% coverage, against 82% for always using fused.
  Picking the best strategy for each question with hindsight would reach 95%, so the room
  is in routing.
- **One run with a 4B judge is noisy.** With 8 questions per type, one question moves a
  type's score by 12 points. Auto and the mode it picked were also run separately on the
  same question, and their coverage scores disagreed on 8 of 24 questions. Read
  differences of a few points as ties.
- **Latency reflects the hardware.** Median answers take more than a minute on an M1 Air,
  even with qwen3's thinking mode already off. Graph global sends about 2.5 times as many
  input tokens as vector.

#### After the router change

The router now hedges to fused when it is unsure ([ADR 0009](docs/adr/0009-router-fusion-and-compare.md)).
It was then re-run on the same machine
([router only](backend/evals/results/history/2026-12-09-saltmarsh-router.md),
[Auto answers](backend/evals/results/history/2026-12-09-saltmarsh-auto.md)):

- **Routing improved.** 96% of questions now go to the strategy expected for their type,
  up from 79%. No multi-hop or theme question goes to vector search any more (4 did
  before).
- **Auto's retrieval is now the best of any strategy.** Its MRR is 0.89, against 0.86 for
  vector and 0.79 for fused. Retrieval is deterministic: the new run found the same
  passages as the earlier run for each of the 24 questions.
- **The answer scores do not show the improvement.** Scored with the earlier run's answers
  for the strategies it now picks, Auto would reach 85% key-point coverage, ahead of
  fused's 82%. Its own new answers scored 69%. The paired difference from fused is
  −13 points, with a 95% interval of −27 to −1 over questions. These answers came from
  exactly the same passages, so the gap lies in answering and grading, not in routing.

Two things about how the answers were produced can explain the gap. The first is
confirmed, but how much of the gap each one causes has not been measured:

- **Ollama's context window.** Below 24 GB of GPU memory (an M1 Air, or a CPU container),
  Ollama's default context is 4k tokens. Graph and fused prompts are about 3,200 tokens at
  the median, so a long answer runs past the window. Ollama then drops part of the prompt
  without any error, and a long prompt loses its system prompt and first passages. Lumen
  now sets the window explicitly (`OLLAMA_NUM_CTX`, default 8k) and logs a warning when a
  request may not fit. It did happen during these runs: Ollama's server log on that Mac
  shows `truncating input prompt` 11 times. That line only covers prompts cut on input,
  and the log does not say which questions were affected.
- **Sampling noise.** Answers are sampled at temperature 0.2, and the 4B model also does
  the grading. Evals now fix the sampling seed, so the same passages give the same answer
  from run to run. The report checks this ("Repeatability") and gives the paired interval
  above, so a difference that this eval can't resolve is labelled as such.

None of the numbers above use these fixes. The next full run will show whether Auto beats
fused once the answers are no longer cut short.

The retrieval part also runs in CI (vector only, CPU embeddings, no reranker), with
similar numbers: recall@6 is 100% for facts, 94% for multi-hop and 68% for themes.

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
| M5 Ship | Recorded static demo, deploy | Public demo link |

## License

[MIT](LICENSE)
