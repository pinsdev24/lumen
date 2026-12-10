import os
from collections.abc import AsyncIterator, Iterator

import fakeredis
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from app.api.graphql.context import AppResources
from app.config import Settings
from app.main import create_app

# Pipeline tests parse with the light parser: no models to load. Docling is tested on
# its own in test_parsing.py (tests marked "docling" load its models).
os.environ.setdefault("PDF_PARSER", "pdfplumber")


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = fakeredis.FakeAsyncRedis(decode_responses=True)
    yield client
    await client.aclose()


async def _ok() -> None:
    return None


async def _down() -> None:
    raise ConnectionError("connection refused")


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test")


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    application = create_app(settings, use_lifespan=False)
    application.state.resources = AppResources(
        settings=settings,
        redis=fakeredis.FakeAsyncRedis(decode_responses=True),
        queue=None,
        health_checks={"postgres": _ok, "redis": _ok, "neo4j": _ok, "ollama": _down},
    )
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
