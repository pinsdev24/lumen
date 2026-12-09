# 0009. Route each question, fuse when unsure, and compare side by side

- Status: accepted
- Date: 2026-12-08

## Context

Lumen answers with vector RAG, graph local search or graph global search. Han et al.
(2025) find that each wins on different questions (specific facts, multi-hop links,
corpus-wide themes) and that choosing a strategy per question, or integrating both,
beats either alone. A reader should not have to know which to pick, but should be able
to see why one was picked and override it.

## Decision

- **An `AUTO` mode, the default.** A router classifies the question as `fact`,
  `multi_hop`, `theme` or `mixed`, mapped to vector, graph local, graph global and fused.
- **Rule signals first, then the model.** Rules are free and instant: wording patterns
  (themes, connections, facts) and the graph entities the question names, matched
  against the document's entity names and aliases. The chat model then classifies with
  one small structured-output call, given the question and the signals as hints. If it
  fails or answers nonsense, the rules decide. `ROUTER_METHOD=rules` never calls a
  model (useful for the cost-capped demo). Without a ready graph there is nothing to
  choose, so no model call is made and vector search answers.
- **Everything about the decision is stored** on the question (`route`: requested and
  chosen mode, type, method, reason, signals, any error) and shown above the answer.
  An explicit mode is the reader's override and is recorded as such.
- **Fused mode** runs vector retrieval and graph local search concurrently and merges
  their passages with Reciprocal Rank Fusion (k = 60), the same method that merges
  dense and keyword search. A passage both strategies found ranks first. Graph notes
  are passed along as in graph answers. Each passage keeps its rank in both lists.
- **Compare mode** (`compareQuestion`) asks one question in 2 to 4 modes. Each answer is
  its own question and job, so they stream side by side and their latency and tokens are
  measured independently. The Compare tab shows a metrics table under the answers.

## Consequences

- A routed answer costs one extra small model call (about 200 tokens on the default
  model); rules-only routing costs nothing.
- The router can be scored: the eval runner reports how often it picks the strategy
  expected for each question type and how close `AUTO` gets to the best strategy per
  question ([ADR 0010](0010-evals-and-quality-gate.md)).
- A learned router trained on eval results stays a stretch goal.

## Update (2026-12-09): hedge to fused

The first full eval (MacBook Air M1, qwen3:4b) showed that a wrong route costs more in one
direction:

- Fused answered facts as well as vector did (100% coverage), and lost little elsewhere.
- Multi-hop and theme questions sent to vector search lost key points.

The router sent 4 of the 16 multi-hop and theme questions to vector search. So the router
now hedges towards fused:

- The prompt defines each type more strictly, gives examples from other documents, and
  says "mixed" (fused) when in doubt.
- New wording signals: two-part questions, "what does the report say about", "main/biggest
  ...s", "help", "role", "involved".
- The rules default to mixed instead of fact when no wording settles the question.
- A model answer that the rules contradict is changed to mixed: "fact" for a two-part
  question, for one that names two or more graph entities, or for one with theme wording,
  and "theme" for a question that names two or more entities.

The goal is for Auto to beat always using fused (82% coverage in that run). A perfect
router reached 85% there.

The signals and examples were chosen after looking at the eval set's misses. A held-out
set (`saltmarsh-heldout.yaml`, 18 questions written afterwards and not used for tuning)
checks that they generalise.

