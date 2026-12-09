"""Dependency health checks, exposed through the `health` GraphQL query.

Each check is an async callable that raises on failure. Checks run concurrently with a
per-check timeout, so one slow dependency never blocks the others.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

import httpx
from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

Check = Callable[[], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class ServiceHealth:
    """Outcome of one dependency check."""

    name: str
    ok: bool
    latency_ms: float
    detail: str = ""


async def _timed(name: str, check: Check, timeout_s: float) -> ServiceHealth:
    started = time.perf_counter()
    try:
        await asyncio.wait_for(check(), timeout=timeout_s)
    except TimeoutError:
        return ServiceHealth(name, False, _elapsed_ms(started), f"timed out after {timeout_s:.1f}s")
    except Exception as exc:  # report any failure as unhealthy, never raise
        return ServiceHealth(name, False, _elapsed_ms(started), f"{type(exc).__name__}: {exc}")
    return ServiceHealth(name, True, _elapsed_ms(started))


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


async def run_checks(checks: Mapping[str, Check], timeout_s: float) -> list[ServiceHealth]:
    """Run every check concurrently, each with its own timeout."""
    results = await asyncio.gather(*(_timed(n, c, timeout_s) for n, c in checks.items()))
    return list(results)


def postgres_check(engine: AsyncEngine) -> Check:
    """Check that Postgres answers a query."""

    async def check() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    return check


def redis_check(redis: Redis) -> Check:
    """Check that Redis answers a ping."""

    async def check() -> None:
        await redis.ping()

    return check


def neo4j_check(driver: AsyncDriver) -> Check:
    """Check that Neo4j accepts a connection."""

    async def check() -> None:
        await driver.verify_connectivity()

    return check


def ollama_check(base_url: str) -> Check:
    """Check that the Ollama server answers."""

    async def check() -> None:
        async with httpx.AsyncClient(base_url=base_url) as client:
            response = await client.get("/api/version")
            response.raise_for_status()

    return check
