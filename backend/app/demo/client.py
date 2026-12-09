"""A small GraphQL client for the recorder: queries over HTTP, subscriptions over the
graphql-transport-ws protocol (the one the browser uses), uploads over REST."""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
from websockets.asyncio.client import connect
from websockets.typing import Subprotocol


class GraphQLError(RuntimeError):
    pass


class ApiUnavailable(GraphQLError):
    """The API, or the database behind it, is down for now: a read can be tried again."""


# What the API says while Postgres restarts after a crash (asyncpg and SQLAlchemy wording).
UNAVAILABLE_MARKERS = (
    "recovery mode",
    "not yet accepting connections",
    "CannotConnectNow",
    "ConnectionDoesNotExist",
    "connection was closed",
    "Connection refused",
    "OperationalError",
    "InterfaceError",
)


class LumenClient:
    def __init__(self, api: str, *, timeout: float = 120.0) -> None:
        self.api = api.rstrip("/")
        self._http = httpx.AsyncClient(base_url=self.api, timeout=timeout)

    async def execute(self, document: str, variables: dict[str, Any] | None = None) -> Any:
        try:
            response = await self._http.post(
                "/graphql", json={"query": document, "variables": variables or {}}
            )
        except httpx.TransportError as exc:
            raise ApiUnavailable(f"the API did not answer ({type(exc).__name__})") from exc
        if response.status_code in {502, 503, 504}:
            raise ApiUnavailable(f"the API answered {response.status_code}")
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            message = "; ".join(e.get("message", "") for e in body["errors"])
            if any(marker in message for marker in UNAVAILABLE_MARKERS):
                raise ApiUnavailable(message)
            raise GraphQLError(message)
        return body["data"]

    async def subscribe(
        self, document: str, variables: dict[str, Any] | None = None
    ) -> AsyncIterator[Any]:
        """Yield the data of every event until the server completes the subscription."""
        url = "ws" + self.api.removeprefix("http") + "/graphql"
        # A busy laptop can stall for a minute: allow that before calling the link dead.
        async with connect(
            url, subprotocols=[Subprotocol("graphql-transport-ws")], ping_timeout=120
        ) as ws:
            await ws.send(json.dumps({"type": "connection_init"}))
            op_id = str(uuid.uuid4())
            subscribed = False
            async for raw in ws:
                message = json.loads(raw)
                kind = message.get("type")
                if kind == "connection_ack" and not subscribed:
                    subscribed = True
                    payload = {"query": document, "variables": variables or {}}
                    await ws.send(
                        json.dumps({"id": op_id, "type": "subscribe", "payload": payload})
                    )
                elif kind == "ping":
                    await ws.send(json.dumps({"type": "pong"}))
                elif kind == "next" and message.get("id") == op_id:
                    body = message["payload"]
                    if body.get("errors"):
                        raise GraphQLError(str(body["errors"]))
                    yield body["data"]
                elif kind == "error" and message.get("id") == op_id:
                    raise GraphQLError(str(message.get("payload")))
                elif kind == "complete" and message.get("id") == op_id:
                    return

    async def upload(self, path: Path) -> dict[str, Any]:
        with path.open("rb") as handle:
            response = await self._http.post(
                "/api/documents", files={"file": (path.name, handle, "application/pdf")}
            )
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    async def file(self, document_id: str) -> bytes:
        response = await self._http.get(f"/api/documents/{document_id}/file")
        response.raise_for_status()
        return response.content

    async def aclose(self) -> None:
        await self._http.aclose()
