"""Retry database writes across a short Postgres outage.

When a Postgres backend crashes, the server restarts every connection and spends a few
seconds in recovery ("the database system is in recovery mode"). A pipeline run that
hits that window should not die, and above all should not stay RUNNING forever because
the write that would have marked it failed hit the same window.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError

logger = logging.getLogger(__name__)

# Delays between attempts, in seconds: about a minute in all, longer than a recovery.
RETRY_DELAYS = (1.0, 2.0, 4.0, 8.0, 15.0, 30.0)


def is_transient(exc: BaseException) -> bool:
    """True for errors that mean the database is unreachable, not that the write is wrong."""
    if isinstance(exc, OperationalError | InterfaceError):
        return True
    if isinstance(exc, DBAPIError) and exc.connection_invalidated:
        return True
    return isinstance(exc, ConnectionError)


async def retry_db[T](
    action: Callable[[], Awaitable[T]],
    *,
    what: str,
    delays: tuple[float, ...] = RETRY_DELAYS,
) -> T:
    """Run `action`, again after each delay while it fails with a transient error.
    `action` must open its own session, so every attempt starts on a fresh connection."""
    for delay in (*delays, None):
        try:
            return await action()
        except Exception as exc:
            if delay is None or not is_transient(exc):
                raise
            logger.warning("%s: database unavailable (%s), retrying in %.0f s", what, exc, delay)
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")
