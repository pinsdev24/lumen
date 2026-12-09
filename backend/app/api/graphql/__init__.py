"""Strawberry GraphQL schema. Resolvers stay thin: they read Postgres and Neo4j or call a
service, and the worker does the heavy lifting."""
