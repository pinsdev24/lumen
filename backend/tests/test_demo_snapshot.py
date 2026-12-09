"""The static demo recorder, against a fake API (no server, no model)."""

import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.demo.client import ApiUnavailable
from app.demo.operations import load_operations, parse_operations
from app.demo.snapshot import (
    RECORDER_OPERATIONS,
    InvalidPlan,
    Recorder,
    RecordingError,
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
INDEXED_AT = "2026-12-09T10:00:00+00:00"
INDEXED_MS = 1_796_810_400_000  # INDEXED_AT in ms since the epoch


class FakeApi:
    """Answers the recorder's operations like a small Lumen with one sample indexed."""

    def __init__(
        self, *, already_indexed: bool = False, history: list[dict[str, Any]] | None = None
    ) -> None:
        self.already_indexed = already_indexed
        self.uploaded = already_indexed
        self.history = history or []
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.polls = 0
        self.asked: list[str] = []
        self.compared: dict[str, list[str]] = {}
        # How many DocumentOverview polls fail as if Postgres were restarting.
        self.outage = 0

    async def upload(self, path: Path) -> dict[str, Any]:
        self.calls.append(("upload", {}))
        self.uploaded = True
        return {"document_id": "d1", "run_id": "r1", "duplicate": False}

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
            if self.outage > 0:
                self.outage -= 1
                raise ApiUnavailable("the database system is in recovery mode")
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
            mine = [{"id": "d1", "filename": "sample.pdf"}] if self.uploaded else []
            return {"documents": [{"id": "other", "filename": "other.pdf"}, *mine]}
        if name == "RunReplay":
            return {"run": {"id": variables["runId"], "events": [{"at": INDEXED_AT}]}}
        if name == "ComparisonDetail":
            ids = [q["id"] for q in self.history if q.get("comparisonId") == variables["id"]]
            return {"comparison": {"id": variables["id"], "questions": [{"id": i} for i in ids]}}
        if name == "DocumentChunks":
            chunks = [{"id": f"k{i}"} for i in range(variables["limit"])]
            return {
                "document": {"id": "d1", "structureCount": 3, "fixedCount": 2, "chunks": chunks}
            }
        if name == "DocumentGraph":
            return {"document": {"graph": {"entities": [{"id": "e1"}, {"id": "e2"}]}}}
        if name == "QuestionHistory" and self.history:
            return {"document": {"questions": self.history}}
        if name == "QuestionHistory":
            recorded = self.asked and [f"q{i + 1}" for i in range(len(self.asked))]
            ids = [
                "old",
                *reversed([i for c in self.compared.values() for i in c]),
                *reversed(recorded or []),
            ]
            return {"document": {"questions": [{"id": i} for i in reversed(ids)]}}
        if name == "QuestionDetail":
            return {"question": {**QUESTION, "id": variables["id"], "createdAt": INDEXED_AT}}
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


async def test_recorder_reuses_an_indexed_document_without_uploading_it(tmp_path: Path) -> None:
    # Uploading an indexed file again would start a new run in the background.
    (tmp_path / "sample.pdf").write_bytes(b"%PDF")
    plan_path = tmp_path / "demo.yaml"
    plan_path.write_text("documents:\n  - file: sample.pdf\n    ask:\n      - Only?\n")
    api = FakeApi(already_indexed=True)
    recorder = Recorder(api, load_operations(GQL_TS), tmp_path, poll_s=0, log=lambda _: None)
    document = await recorder.index(load_plan(plan_path).documents[0])
    assert document is not None
    names = [name for name, _ in api.calls]
    assert "upload" not in names and "ReprocessDocument" not in names
    assert (document.run_id, document.indexed_at) == ("r1", INDEXED_MS)


async def test_recorder_waits_while_the_database_restarts(tmp_path: Path) -> None:
    # Postgres crashing mid-run must not end a recording that took an hour to get there.
    (tmp_path / "sample.pdf").write_bytes(b"%PDF")
    plan_path = tmp_path / "demo.yaml"
    plan_path.write_text("documents:\n  - file: sample.pdf\n    ask:\n      - Only?\n")
    planned = load_plan(plan_path).documents[0]
    api = FakeApi()
    api.outage = 3
    notes: list[str] = []
    recorder = Recorder(
        api, load_operations(GQL_TS), tmp_path, poll_s=0, log=notes.append, retry_delays=(0,) * 3
    )
    document = await recorder.index(planned)
    assert document is not None and document.run_id == "r1"
    assert sum("unavailable" in note for note in notes) == 3

    # It gives up, with a hint, once the outage outlasts every retry.
    api = FakeApi()
    api.outage = 10
    recorder = Recorder(
        api, load_operations(GQL_TS), tmp_path, poll_s=0, log=notes.append, retry_delays=(0,) * 3
    )
    with pytest.raises(RecordingError, match="stayed unavailable"):
        await recorder.index(planned)
    # A mutation is never sent twice: one upload only.
    assert [name for name, _ in api.calls].count("upload") == 1


class FakeStreams:
    def __init__(self, times: dict[str, list[int]]) -> None:
        self.times = times

    async def event_times(self, question_id: str) -> list[int] | None:
        return self.times.get(question_id)


def asked_at(seconds: int) -> str:
    return datetime.fromtimestamp(INDEXED_MS / 1000 + seconds, UTC).isoformat()


async def test_recent_answers_are_reused_from_their_event_streams(tmp_path: Path) -> None:
    (tmp_path / "sample.pdf").write_bytes(b"%PDF")
    plan_path = tmp_path / "demo.yaml"
    plan_path.write_text(
        "documents:\n  - file: sample.pdf\n    ask:\n      - Fresh?\n      - Stale?\n"
        "    compare:\n      - question: Both?\n        modes: [VECTOR, FUSED]\n"
    )
    auto = {"requested": "AUTO"}
    history: list[dict[str, Any]] = [
        {
            "id": "a1",
            "text": "fresh?",
            "mode": "VECTOR",
            "route": auto,
            "status": "ANSWERED",
            "createdAt": asked_at(60),
        },
        # Asked before the newest run finished: its graph may be gone, so it is asked again.
        {
            "id": "a0",
            "text": "Stale?",
            "mode": "VECTOR",
            "route": auto,
            "status": "ANSWERED",
            "createdAt": asked_at(-60),
        },
        *(
            {
                "id": f"c-{m}",
                "text": "Both?",
                "mode": m,
                "comparisonId": "cmp",
                "route": {"requested": m},
                "status": "ANSWERED",
                "createdAt": asked_at(120),
            }
            for m in ("VECTOR", "FUSED")
        ),
    ]
    start = INDEXED_MS + 60_000
    streams = FakeStreams(
        {
            "a1": [start + 500, start + 900, start + 1500, start + 4000],
            "a0": [1, 2, 3, 4],
            "c-VECTOR": [INDEXED_MS + 120_000 + d for d in (100, 200, 300, 400)],
            "c-FUSED": [INDEXED_MS + 120_000 + d for d in (100, 250, 350, 900)],
        }
    )
    api = FakeApi(already_indexed=True, history=history)
    recorder = Recorder(
        api, load_operations(GQL_TS), tmp_path, poll_s=0, log=lambda _: None, streams=streams
    )
    for planned in load_plan(plan_path).documents:
        document = await recorder.index(planned)
        assert document is not None
        found = await recorder._history(document)
        assert await recorder._reuse_answer(document, "Fresh?", found)
        assert not await recorder._reuse_answer(document, "Stale?", found)
        assert await recorder._reuse_comparison(document, planned.compare[0], found)
    assert [e["t"] for e in recorder.question_events["a1"]] == [500, 900, 1500, 4000]
    assert document is not None
    assert document.comparisons[0]["questionIds"] == ["c-VECTOR", "c-FUSED"]
    assert recorder.reused == 3
    assert api.asked == []


def recorded_history() -> tuple[list[dict[str, Any]], FakeStreams]:
    """One answer asked after the newest run, with its event stream; one asked before."""
    auto = {"requested": "AUTO"}
    history: list[dict[str, Any]] = [
        {
            "id": "a1",
            "text": "Fresh?",
            "mode": "VECTOR",
            "route": auto,
            "status": "ANSWERED",
            "createdAt": asked_at(60),
        },
        {
            "id": "a0",
            "text": "Stale?",
            "mode": "VECTOR",
            "route": auto,
            "status": "ANSWERED",
            "createdAt": asked_at(-60),
        },
    ]
    start = INDEXED_MS + 60_000
    return history, FakeStreams({"a1": [start + d for d in (100, 200, 300, 400)]})


async def test_reuse_only_builds_the_demo_without_asking_anything(tmp_path: Path) -> None:
    # After a recording dies near the end, what it recorded is enough for a demo: build it
    # with no model call, and say what is missing.
    (tmp_path / "sample.pdf").write_bytes(b"%PDF")
    plan_path = tmp_path / "demo.yaml"
    plan_path.write_text(
        "documents:\n  - file: sample.pdf\n    ask:\n      - Fresh?\n      - Stale?\n"
        "    compare:\n      - question: Both?\n        modes: [VECTOR, FUSED]\n"
        "  - file: missing.pdf\n    ask:\n      - Anything?\n"
    )
    history, streams = recorded_history()
    api = FakeApi(already_indexed=True, history=history)
    recorder = Recorder(
        api,
        load_operations(GQL_TS),
        tmp_path,
        poll_s=0,
        log=lambda _: None,
        streams=streams,
        reuse_only=True,
    )
    snapshot = await recorder.run(load_plan(plan_path))

    sent = {name for name, _ in api.calls}
    assert not sent & {"upload", "ReprocessDocument", "AskQuestion", "CompareQuestion"}
    [document] = snapshot["documents"]
    assert [q["id"] for q in document["questions"]] == ["a1"]
    assert document["comparisons"] == []
    assert recorder.left_out == [
        "sample.pdf: Stale?",
        "sample.pdf: compare Both?",
        "missing.pdf (not indexed by its newest run)",
    ]

    # With nothing indexed there is no demo to build.
    recorder = Recorder(
        FakeApi(), load_operations(GQL_TS), tmp_path, log=lambda _: None, reuse_only=True
    )
    with pytest.raises(RecordingError, match="nothing to show"):
        await recorder.run(load_plan(plan_path))


class DroppingApi(FakeApi):
    """Loses the live connection the first time, as when the recording machine froze."""

    def __init__(self) -> None:
        super().__init__(already_indexed=True)
        self.dropped = False

    async def subscribe(
        self, document: str, variables: dict[str, Any] | None = None
    ) -> AsyncIterator[Any]:
        if not self.dropped:
            self.dropped = True
            raise TimeoutError("keepalive ping timeout")
        async for data in super().subscribe(document, variables):
            yield data


async def test_an_answer_whose_live_events_were_lost_is_timed_from_its_stream(
    tmp_path: Path,
) -> None:
    api = DroppingApi()
    streams = FakeStreams({"q1": [INDEXED_MS + d for d in (300, 600, 900, 1200)]})
    notes: list[str] = []
    recorder = Recorder(
        api, load_operations(GQL_TS), tmp_path, poll_s=0, log=notes.append, streams=streams
    )
    await recorder._record_events("q1", started=0.0)
    assert [e["t"] for e in recorder.question_events["q1"]] == [300, 600, 900, 1200]
    assert recorder.question_events["q1"][-1]["event"]["kind"] == "ANSWERED"
    assert any("lost the live events" in note for note in notes)
