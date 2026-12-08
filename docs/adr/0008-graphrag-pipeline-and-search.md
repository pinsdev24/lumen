# 0008. GraphRAG: extraction, resolution, communities, and graph search that cites chunks

- Status: accepted
- Date: 2026-12-08

## Context

[ADR 0004](0004-graphrag-built-in-house.md) chose to build GraphRAG as Lumen's own
stages. This records how. The graph has to work with a 4B local model (qwen3:4b), stay
within the hosted demo's budget of no more than $1 a month, and give answers that cite
and highlight passages exactly like vector answers, so the two strategies can be compared
on the same questions.

## Decision

- **Extraction with structured output.** Each chunk goes to the chat model once, with a
  JSON schema of entities (name, type from a fixed list, description) and relations
  (source, target, description, strength 1 to 10). Ollama takes the schema in `format`,
  Claude in `output_config.format`, OpenAI-compatible servers in `response_format`.
  Replies are still validated: relations whose ends were not extracted are dropped and
  strengths are clamped. Chunks run concurrently (`GRAPH_CONCURRENCY`, 4 by default);
  a failed chunk is reported and skipped, and the stage fails only if every chunk fails.
- **Entity resolution in passes, cheapest first.** Mentions merge when their
  normalised names match (accents, case, punctuation, leading articles), when one is the
  other's acronym, when spellings are close (ratio 0.88 or more, unless their numbers
  differ, so "Section 1" never merges with "Section 2"), and when embeddings are close
  (cosine 0.92 or more) with the same type and a shared word. The most mentioned, most
  complete name wins. Every merge is kept and shown in the pipeline view. Entity ids are
  `uuid5(document, name)`, so a re-run keeps the same ids.
- **Leiden from networkx.** `networkx.community.leiden_partitions` (BSD, seed 42,
  modularity) on the relation graph weighted by strength. We keep two levels: fine
  communities for local search and colouring, coarse themes for global search.
  igraph's leidenalg, named in ADR 0004, is GPL; networkx keeps the project MIT-clean
  and needs no compiled extension.
- **Community reports.** Each community of two or more entities gets a title, summary
  and up to five findings from the model (structured output again), coarse level first,
  capped by `GRAPH_MAX_REPORTS` (40) so a large document cannot run up a hosted bill.
  Communities over the cap are named from their top entities.
- **Neo4j holds the graph.** `(:Document)`, `(:Chunk)`, `(:Entity)` with an embedding in
  the `entity_embedding` vector index, `RELATED` with weight and descriptions,
  `IN_COMMUNITY` and `PARENT`. Entities and relations keep the chunk ids they came from;
  chunk text stays in Postgres.
- **Local search.** Seed entities from the vector index, their strongest relations and
  neighbours, and the reports of their communities. Chunks are scored by the similarity
  of the seeds that mention them plus the weight of the relations found in them.
- **Global search.** A map step asks the model for scored points from each coarse
  community report (`GLOBAL_MAX_COMMUNITIES`, 8), concurrently. The best points become
  notes, and the chunks behind the most relevant communities become passages.
- **Graph answers cite chunks, not summaries.** Both searches return numbered passages
  from Postgres, so the citation check, the PDF highlight and the inspector work
  unchanged. Reports and points go to the model as notes it may use but not cite.
  The entities, relations and communities used are stored with the question as its
  answer path, which the UI draws.
- **The graph is optional.** Vector stages run first and the document is answerable as
  soon as they finish. `GRAPH_ENABLED=false`, or no chat model, skips the graph stages
  with a reason. Graph modes are refused until the graph is ready.

## Consequences

- A graph costs one model call per chunk plus up to 40 report calls. On the local model
  that is time, not money; on a hosted model the hosted demo replays sample graphs
  instead of building new ones.
- Small models extract noisy graphs. Resolution, validation and per-chunk failure
  tolerance keep them usable; M4's evals will measure how much a better model helps.
- Graph and vector answers share one answer format, so compare mode and evals in M4
  can score them side by side.
