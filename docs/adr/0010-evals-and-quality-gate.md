# 0010. Evaluate every strategy on tagged questions, and gate retrieval in CI

- Status: accepted
- Date: 2026-12-08

## Context

The claim that each strategy wins on different questions has to be measured, not
asserted, and a change that makes retrieval worse should fail CI. Graph strategies need
a chat model, which CI does not have, and model-graded scores are biased.

## Decision

- **An original sample document** (`samples/`, a fictional water cooperative's annual
  report written for Lumen, MIT like the code) with facts spread across sections, chains
  that link them (a project, its funder, the funder's founder), and themes that span the
  whole text. Original text means no licence questions and exact gold evidence.
- **Tagged questions** (`backend/evals/sets/`): 24 questions, 8 each of `fact`,
  `multi_hop` and `theme`. Each lists exact evidence phrases from the document and the
  key points a complete answer makes. Evidence is matched as text, not chunk ids, so the
  set survives chunking changes; a test checks every phrase still occurs.
- **The app's own code path.** The runner asks every question in every strategy through
  `answer_question` (router, retrieval, generation, citation check), or stops after
  retrieval with `--retrieval-only`.
- **Metrics.** Deterministic: evidence recall@k (share of evidence phrases in the top k
  passages) and MRR. Model-graded, with the judge named in the report: faithfulness
  (share of the answer's claims the passages support) and key-point coverage. Also
  latency, tokens, router accuracy per type, and Auto against the best single strategy
  and the per-question oracle. Results go to JSON (every answer) and Markdown.
- **A CI gate on retrieval only.** CI runs vector retrieval with CPU embeddings
  (`EMBED_PROVIDER=fastembed`, nomic-embed-text v1.5 quantised, the same model Ollama
  serves) and fails below `evals/thresholds.yaml`. No chat model, no reranker (so a
  failed model download cannot change the score), graph disabled.
- **Full runs are local**: `make eval` against the compose stack with Ollama, at no cost.

## Consequences

- One small document makes recall easy at large k; the report shows k = 3 and k = 6 and
  MRR, and more sample documents arrive with M5's seeded demo.
- The CI gate covers vector retrieval only. Graph quality is measured by `make eval`,
  whose committed report is what the README quotes.
- The judge is the configured chat model unless changed; a small local judge is lenient,
  so its scores are best read relative to each other.

## Update (2026-12-09): repeatable answers and honest differences

When Auto was run again after the router change, it found the same passages as before for
all 24 questions. Yet its key-point coverage fell from a projected 85% to 69%, so on this
setup the answer scores move more between runs than the strategies differ. Changes:

- Runs fix the answer model's seed and keep the app's temperature. The same passages then
  give the same answer and the same score, and the report says which sampling it used.
- The report checks this. It counts how often Auto's answer matches, word for word, the
  answer of the strategy it routed to, in the same run or the baseline run. It also gives
  Auto's score computed with those answers.
- The report gives Auto minus the best single strategy, with a seeded 95% bootstrap
  interval over questions. An interval that includes 0 is reported as "cannot tell apart",
  not as a win.
- Lumen sends an explicit context window to Ollama (`OLLAMA_NUM_CTX`, default 8k). The
  default window, 4k below 24 GB of GPU memory, silently cut long graph prompts and their
  answers. That is a bug in the app, not only in the eval.

