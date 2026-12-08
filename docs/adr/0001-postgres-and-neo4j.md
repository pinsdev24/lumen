# 0001. Postgres for documents and vectors, Neo4j for the knowledge graph

- Status: accepted
- Date: 2026-12-08

## Context

Lumen needs three kinds of retrieval: dense vectors, keyword (BM25-style) search, and
multi-hop traversal over a knowledge graph of entities, relations and communities.
A single store could do all three (Postgres with recursive SQL, or Neo4j with its
vector index), but each is weakest at the part it was not built for.

## Decision

- **Postgres 16 + pgvector** is the source of truth for documents, chunks, embeddings,
  full-text indexes, pipeline runs and events. Hybrid vector + keyword search is one SQL
  query, which keeps Reciprocal Rank Fusion simple and transactional.
- **Neo4j 5 Community** holds the knowledge graph. Cypher expresses neighbourhood
  expansion and path queries directly, and Neo4j Browser gives a free graph inspector.
- Every graph entity and relation stores the ids of the Postgres chunks it was
  extracted from. Graph answers cite passages the same way vector answers do.

## Consequences

- Two databases to run, back up and keep consistent. Postgres wins any conflict: the
  graph can always be rebuilt from chunks.
- The graph build is a pipeline stage that writes to Neo4j only after chunks are
  committed, so a failed graph stage never leaves orphaned chunks.
