# 0007. Hybrid retrieval with RRF and a cross-encoder, and checked citations

- Status: accepted
- Date: 2026-12-08

## Context

Vector RAG has to answer specific questions about one document, cite the passages it
used, and show why each passage was picked. Dense embeddings handle paraphrase but blur
exact names, numbers and rare terms; keyword search is the reverse. A small local model
(qwen3:4b by default) also cites less reliably than a hosted one.

## Decision

- **Two retrievers in Postgres.** Dense: pgvector cosine distance over the HNSW index,
  with `hnsw.iterative_scan = relaxed_order` so the per-document filter still returns
  enough rows. Keyword: `ts_rank_cd` over the generated `tsvector` column, with the
  question's lexemes OR-ed (a question rarely has every word in one passage).
  No extra search engine to run.
- **Reciprocal Rank Fusion (k = 60).** Cosine similarity and `ts_rank_cd` have unrelated
  scales; RRF merges ranks, so nothing needs normalising or tuning.
- **Cross-encoder rerank of the fused head** (top 20 by default) with
  `Xenova/ms-marco-MiniLM-L-6-v2` through fastembed (ONNX Runtime, no PyTorch, ~80 MB).
  The worker loads it at startup. If it cannot load (offline first run), answers use the
  fused order, the inspector says so, and the load is retried after five minutes.
- **Numbered passages and checked citations.** The top passages (6 by default) are
  given as `[1]..[n]` with page and section. Every `[n]` in the answer is checked:
  valid ones map to chunk ids; invalid ones are stored and shown struck through rather
  than linked to a wrong source.
- **Everything is recorded.** Each candidate's dense, keyword, fused and rerank rank and
  score, the prompt passages, per-step timings and token usage are stored on the
  question row, so the inspector and replays need no recomputation.
- **Providers behind one streaming interface:** Ollama (`/api/chat`, with thinking off so
  reasoning models do not leak it into the answer), Claude through the Anthropic SDK
  (server-side refusal fallbacks on), and any OpenAI-compatible server.

## Consequences

- One database serves both retrievers; a document's questions are answerable as soon as
  the Index stage finishes.
- The reranker adds roughly 50 to 300 ms on CPU for 20 passages, and shows up as its
  own bar in the timings.
- Hybrid weighting is fixed (plain RRF). The M4 evals will show whether a weighted
  fusion or a different `k` is worth it.
