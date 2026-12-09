"""FastAPI application: GraphQL at /graphql (HTTP and WebSocket), liveness at /healthz."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from starlette.requests import HTTPConnection
from strawberry.fastapi import GraphQLRouter
from strawberry.subscriptions import GRAPHQL_TRANSPORT_WS_PROTOCOL

from app.api.graphql.context import AppResources, Context
from app.api.graphql.schema import schema
from app.api.rest import router as rest_router
from app.config import Settings, get_settings
from app.db.session import make_engine, make_sessionmaker
from app.graph.store import ensure_schema, make_driver
from app.services.health import neo4j_check, ollama_check, postgres_check, redis_check

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the shared connections (Postgres, Redis, arq queue, Neo4j) once per process
    and close them on shutdown."""
    settings: Settings = app.state.settings
    engine = make_engine(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    queue = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    graph = make_driver(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        await ensure_schema(graph, settings.embedding_dimensions)
    except Exception as exc:  # Neo4j may still be starting; the health query reports it
        logger.warning("Neo4j schema setup skipped: %s", exc)
    app.state.resources = AppResources(
        settings=settings,
        redis=redis,
        queue=queue,
        sessions=make_sessionmaker(engine),
        graph=graph,
        health_checks={
            "postgres": postgres_check(engine),
            "redis": redis_check(redis),
            "neo4j": neo4j_check(graph),
            "ollama": ollama_check(settings.ollama_base_url),
        },
    )
    try:
        yield
    finally:
        await queue.aclose()
        await redis.aclose()
        await graph.close()
        await engine.dispose()


async def get_context(connection: HTTPConnection) -> Context:
    """Build the GraphQL context for an HTTP request or a WebSocket connection."""
    return Context(connection.app.state.resources)


def create_app(settings: Settings | None = None, *, use_lifespan: bool = True) -> FastAPI:
    """Build the FastAPI app: CORS, GraphQL at /graphql, the REST routes and /healthz.

    Tests pass `use_lifespan=False` and install their own resources."""
    settings = settings or get_settings()
    app = FastAPI(title="Lumen API", lifespan=lifespan if use_lifespan else None)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    graphql: GraphQLRouter[Context, None] = GraphQLRouter(
        schema,
        context_getter=get_context,
        subscription_protocols=[GRAPHQL_TRANSPORT_WS_PROTOCOL],
        # Strawberry rejects cross-origin WebSockets unless the origin is listed; the
        # web app runs on another port, so it needs the same allow-list as CORS.
        allowed_origins=settings.cors_origins,
    )
    app.include_router(graphql, prefix="/graphql")
    app.include_router(rest_router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "alive"}

    return app


app = create_app()
