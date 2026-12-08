from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.graphql.schema import schema
from app.pipeline.events import PIPELINE_ORDER

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "schema.graphql"


def test_health_reports_degraded_when_a_dependency_is_down(client: TestClient) -> None:
    response = client.post(
        "/graphql",
        json={"query": "{ health { status demoMode services { name ok detail } } }"},
    )
    body = response.json()
    assert "errors" not in body
    health = body["data"]["health"]
    assert health["status"] == "DEGRADED"
    assert health["demoMode"] is False
    by_name = {s["name"]: s for s in health["services"]}
    assert by_name["postgres"]["ok"] is True
    assert by_name["ollama"]["ok"] is False


def test_pipeline_stages_are_exposed_in_order(client: TestClient) -> None:
    body = client.post("/graphql", json={"query": "{ pipelineStages }"}).json()
    assert body["data"]["pipelineStages"] == [s.name for s in PIPELINE_ORDER]


def test_reprocess_reports_a_clear_error_without_a_queue(client: TestClient) -> None:
    query = 'mutation { reprocessDocument(id: "00000000-0000-0000-0000-000000000000") { id } }'
    body = client.post("/graphql", json={"query": query}).json()
    assert body["errors"][0]["message"] == "The job queue is not available."


def test_committed_schema_matches_code() -> None:
    assert SCHEMA_FILE.read_text() == schema.as_str() + "\n", (
        "schema.graphql is out of date: run `make schema`"
    )


def test_websocket_accepts_the_web_app_origin_and_rejects_others(client: TestClient) -> None:
    allowed = {"origin": "http://localhost:3000"}
    with client.websocket_connect(
        "/graphql", subprotocols=["graphql-transport-ws"], headers=allowed
    ) as ws:
        ws.send_json({"type": "connection_init"})
        assert ws.receive_json()["type"] == "connection_ack"

    with pytest.raises(WebSocketDisconnect):  # noqa: SIM117
        with client.websocket_connect(
            "/graphql",
            subprotocols=["graphql-transport-ws"],
            headers={"origin": "https://evil.example"},
        ) as ws:
            ws.receive_json()
