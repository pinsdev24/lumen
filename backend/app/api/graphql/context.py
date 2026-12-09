"""Per-request GraphQL context: the long-lived resources the API opened at startup."""

from collections.abc import Mapping
from dataclasses import dataclass

from arq.connections import ArqRedis
from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from strawberry.fastapi import BaseContext

from app.config import Settings
from app.services.health import Check


@dataclass
class AppResources:
    """Long-lived clients created at startup and shared by every request."""

    settings: Settings
    redis: Redis
    queue: ArqRedis | None
    health_checks: Mapping[str, Check]
    sessions: async_sessionmaker[AsyncSession] | None = None
    graph: AsyncDriver | None = None


class Context(BaseContext):
    """Strawberry context: gives resolvers the shared `AppResources`."""

    def __init__(self, resources: AppResources) -> None:
        super().__init__()
        self.resources = resources
