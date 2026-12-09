"""The static demo recorder, against a fake API (no server, no model)."""

import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from app.demo.operations import load_operations, parse_operations
from app.demo.snapshot import (
    RECORDER_OPERATIONS,
    InvalidPlan,
    Recorder,
    leaks,
    load_plan,
    variables_key,
    write_output,
)

GQL_TS = Path(__file__).parents[2] / "frontend" / "src" / "graphql" / "generated" / "gql.ts"
PLAN = Path(__file__).parents[2] / "samples" / "demo.yaml"


def test_the_frontend_has_every_operation_the_recorder_sends() -> None:
    operations = load_operations(GQL_TS)
    assert set(operations) >= RECORDER_OPERATIONS
    # Fragments travel with the operations that spread them.
    assert "fragment QuestionFields on Question" in operations["QuestionDetail"]
    assert "fragment" not in operations["Documents"]


def test_parse_operations_includes_nested_fragments_once() -> None:
    operations = parse_operations(
        [
            "fragment A on T { id ...B }",
            "fragment B on T { name }",
            "query Q { t { ...A ...B } }",
        ]
    )
    document = operations["Q"]
    assert document.count("fragment A on T") == 1
    assert document.count("fragment B on T") == 1


def test_the_sample_plan_loads() -> None:
    plan = load_plan(PLAN)
    assert [d.file for d in plan.documents] == [
        "saltmarsh-annual-report.pdf",
        "harbourline-outage-review.pdf",
    ]
    for document in plan.documents:
        assert (PLAN.parent / document.file).is_file()
        assert document.ask and document.compare


ONE_COMPARE = "documents:\n  - file: a.pdf\n    compare:\n      - question: q\n        modes: "


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("documents: []", "no documents"),
        ("documents:\n  - file: a.pdf", "nothing to ask"),
        (f"{ONE_COMPARE}[VECTOR]", "2 to 4"),
        (f"{ONE_COMPARE}[VECTOR, NOPE]", "2 to 4"),
        (f"{ONE_COMPARE}[VECTOR, VECTOR]", "2 to 4"),
    ],
)
def test_invalid_plans_are_refused(tmp_path: Path, body: str, message: str) -> None:
    path = tmp_path / "plan.yaml"
    path.write_text(body)
    with pytest.raises(InvalidPlan, match=message):
        load_plan(path)


def test_variables_key_matches_the_frontend() -> None:
    # frontend/src/lib/demo/snapshot.ts builds the same string: sorted keys, no spaces.
    assert variables_key({"strategy": "FIXED", "id": "d1"}) == '{"id":"d1","strategy":"FIXED"}'
    assert variables_key({}) == "{}"


def test_leaks_finds_machine_paths() -> None:
    assert leaks('{"error": "file /Users/me/models not found"}') == ["/Users/"]
    assert leaks('{"answer": "fine"}') == []


QUESTION = {"id": "", "text": "", "status": "ANSWERED"}


class FakeApi:
    """Answers the recorder's operations like a small Lumen with one sample indexed."""

    def __init__(self, *, already_indexed: bool = False) -> None:
        self.already_indexed = already_indexed
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.polls = 0
        self.asked: list[str] = []
        self.compared: dict[str, list[str]] = {}

    async def upload(self, path: Path) -> dict[str, Any]:
        return {"document_id": "d1", "run_id": "r1", "duplicate": self.already_indexed}

    async def file(self, document_id: str) -> bytes:
        return b"%PDF-1.4 fake"

    def _overview(self) -> dict[str, Any]:
        self.polls += 1
        done = self.already_indexed or self.polls > 2
        return {
            "document": {
                "id": "d1",
                "filename": "sample.pdf",
                "status": "READY" if done else "PROCESSING",
                "graphStatus": "READY" if done else "BUILDING",
                "pageCount": 3,
                "runs": [
                    {"id": "r1", "status": "SUCCEEDED" if done else "RUNNING", "createdAt": "t"},
                    {"id": "r0", "status": "FAILED", "createdAt": "t0"},
                ],
            }
        }

    async def execute(self, document: str, variables: dict[str, Any] | None = None) -> Any:
        match = re.search(r"(?:query|mutation|subscription) (\w+)", document)
        assert match
        name, variables = match.group(1), variables or {}
        self.calls.append((name, variables))
        if name == "DocumentOverview":
            return self._overview()
        if name == "AskQuestion":
            self.asked.append(variables["question"])
            assert variables["mode"] == "AUTO"
            return {"askQuestion": {"id": f"q{len(self.asked)}"}}
        if name == "CompareQuestion":
            ids = [f"c{len(self.compared)}-{m}" for m in variables["modes"]]
            self.compared[f"cmp{len(self.compared)}"] = ids
            return {
                "compareQuestion": {
                    "id": f"cmp{len(self.compared) - 1}",
                    "questions": [{"id": i} for i in ids],
                }
            }
        if name == "Documents":
            return {"documents": [{"id": "other"}, {"id": "d1", "filename": "sample.pdf"}]}
        if name == "DocumentChunks":
            chunks = [{"id": f"k{i}"} for i in range(variables["limit"])]
            return {
                "document": {"id": "d1", "structureCount": 3, "fixedCount": 2, "chunks": chunks}
            }
        if name == "DocumentGraph":
            return {"document": {"graph": {"entities": [{"id": "e1"}, {"id": "e2"}]}}}
        if name == "QuestionHistory":
            recorded = self.asked and [f"q{i + 1}" for i in range(len(self.asked))]
            ids = [
                "old",
                *reversed([i for c in self.compared.values() for i in c]),
                *reversed(recorded or []),
            ]
            return {"document": {"questions": [{"id": i} for i in reversed(ids)]}}
        if name == "QuestionDetail":
            return {"question": {**QUESTION, "id": variables["id"]}}
        return {name: variables}

    async def subscribe(
        self, document: str, variables: dict[str, Any] | None = None
    ) -> AsyncIterator[Any]:
        question_id = (variables or {})["questionId"]
        for kind in ("STATUS", "ROUTED", "TOKEN", "ANSWERED"):
            yield {
                "questionEvents": {
                    "kind": kind,
                    "message": question_id,
                    "text": "",
                    "question": None,
                }
            }


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 0.25
        return self.now


async def test_recorder_indexes_asks_and_keeps_only_what_the_demo_shows(tmp_path: Path) -> None:
    plan_path = tmp_path / "demo.yaml"
    (tmp_path / "sample.pdf").write_bytes(b"%PDF")
    plan_path.write_text(
        "documents:\n  - file: sample.pdf\n    ask:\n      - First?\n      - Second?\n"
        "    compare:\n      - question: Both?\n        modes: [VECTOR, GRAPH_GLOBAL]\n"
    )
    api = FakeApi()
    recorder = Recorder(
        api, load_operations(GQL_TS), tmp_path, poll_s=0, log=lambda _: None, clock=Clock()
    )
    snapshot = await recorder.run(load_plan(plan_path))

    assert api.asked == ["First?", "Second?"]
    [document] = snapshot["documents"]
    assert document["runId"] == "r1"
    assert [q["text"] for q in document["questions"]] == ["First?", "Second?"]
    assert document["comparisons"][0]["modes"] == ["VECTOR", "GRAPH_GLOBAL"]
    responses = snapshot["responses"]
    # Only the demo's documents, its indexing run and its questions, in plan order.
    assert [d["id"] for d in responses["Documents"]["{}"]["documents"]] == ["d1"]
    overview = responses["DocumentOverview"][variables_key({"id": "d1"})]["document"]
    assert [r["id"] for r in overview["runs"]] == ["r1"]
    history = responses["QuestionHistory"][variables_key({"documentId": "d1"})]["document"]
    assert [q["id"] for q in history["questions"]] == ["q1", "q2", "c0-VECTOR", "c0-GRAPH_GLOBAL"]
    # Chunks are stored whole, keyed without the page, so the browser can page them.
    chunks = responses["DocumentChunks"][variables_key({"id": "d1", "strategy": "STRUCTURE"})]
    assert len(chunks["document"]["chunks"]) == 3
    assert set(responses["EntityDetail"]) == {
        variables_key({"id": "e1"}),
        variables_key({"id": "e2"}),
    }
    assert len(responses["QuestionDetail"]) == 4
    # Every event keeps its arrival time, in ms since the question was asked.
    events = snapshot["questionEvents"]["q1"]
    assert [e["event"]["kind"] for e in events] == ["STATUS", "ROUTED", "TOKEN", "ANSWERED"]
    times = [e["t"] for e in events]
    assert times == sorted(times) and times[0] > 0

    path = await write_output(api, snapshot, tmp_path / "out")
    assert json.loads(path.read_text())["version"] == 1
    assert (tmp_path / "out" / "files" / "d1.pdf").read_bytes().startswith(b"%PDF")


async def test_recorder_reuses_an_indexed_document(tmp_path: Path) -> None:
    (tmp_path / "sample.pdf").write_bytes(b"%PDF")
    plan_path = tmp_path / "demo.yaml"
    plan_path.write_text("documents:\n  - file: sample.pdf\n    ask:\n      - Only?\n")
    api = FakeApi(already_indexed=True)
    recorder = Recorder(api, load_operations(GQL_TS), tmp_path, poll_s=0, log=lambda _: None)
    await recorder.index(load_plan(plan_path).documents[0])
    assert "ReprocessDocument" not in [name for name, _ in api.calls]
