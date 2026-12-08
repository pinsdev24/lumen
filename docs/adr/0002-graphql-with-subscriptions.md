# 0002. GraphQL API with subscriptions over WebSocket

- Status: accepted
- Date: 2026-12-08

## Context

The frontend needs live pipeline progress, nested graph data (entity, its relations,
their source chunks) and a typed contract it can generate code from.

## Decision

Strawberry GraphQL on FastAPI, `graphql-transport-ws` for subscriptions. The schema is
exported to `schema.graphql` at the repo root; a backend test fails if it drifts from
the code, and the frontend generates TypeScript types from it with GraphQL Codegen.

## Consequences

- One typed contract for queries, mutations and live events.
- Nested queries map naturally onto graph traversal.
- Caching and rate limiting are per operation rather than per URL. Persisted queries
  are a stretch goal if the hosted demo needs them.
- File uploads are the exception: `POST /api/documents` takes plain multipart form data
  and returns ids that the client follows over GraphQL. It works with any HTTP client and
  needs no CSRF exception on the GraphQL route.
