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
