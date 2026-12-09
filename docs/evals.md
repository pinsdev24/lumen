# Evaluating each strategy

`make eval` asks 24 questions about a sample document in every strategy (Auto, Vector,
Graph: local, Graph: global, Fused) and scores them. The questions are tagged as specific
facts, multi-hop links or whole-document themes, and each lists the exact evidence
phrases a good set of passages contains and the key points a complete answer makes.
The sample is an original text written for Lumen
([`samples/`](../samples/src/saltmarsh-annual-report.md)), so the evidence is exact and the
licence is the project's own.

| Metric | What it measures |
| --- | --- |
| Evidence recall@k, MRR | Did retrieval find the passages that hold the answer, and how high? Deterministic. |
| Faithfulness | Share of the answer's claims that its passages support (graded by a judge model). |
| Key-point coverage | Share of the expected key points the answer makes (judge model). |
| Router accuracy | How often Auto picks the strategy expected for the question type, and how close it gets to the best strategy per question. |
| Latency, tokens | The cost of each strategy. |

## Running it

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
retrieval drops below [`evals/thresholds.yaml`](../backend/evals/thresholds.yaml)
(`make eval-gate` locally). Design: [ADR 0010](adr/0010-evals-and-quality-gate.md).

## Results

These scores come from one run on a MacBook Air M1, with qwen3:4b as both the answer model
and the judge, nomic-embed-text embeddings, and Ollama running natively. The full report is
in [`backend/evals/results/saltmarsh.md`](../backend/evals/results/saltmarsh.md).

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

## After the router change

The router now hedges to fused when it is unsure ([ADR 0009](adr/0009-router-fusion-and-compare.md)).
It was then re-run on the same machine
([router only](../backend/evals/results/history/2026-12-09-saltmarsh-router.md),
[Auto answers](../backend/evals/results/history/2026-12-09-saltmarsh-auto.md)):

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
