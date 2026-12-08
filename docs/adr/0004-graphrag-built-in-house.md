# 0004. Build GraphRAG in-house rather than wrap a library

- Status: accepted
- Date: 2026-12-08

## Context

Libraries such as Microsoft GraphRAG and LightRAG implement graph-based retrieval end to
end. Wrapping one would be faster, but the pipeline would be opaque: stages could not be
streamed to the live view, swapped, or measured individually.

## Decision

Implement extraction (structured output), entity resolution, Leiden community detection,
community summaries, and local and global search as Lumen's own pipeline stages.
Use proven building blocks for the algorithms (networkx for Leiden, see ADR 0008).

## Consequences

- Every step is visible, testable and comparable with vector RAG on the same questions.
- More code to own. The eval set guards quality, and published methods guide the design.
