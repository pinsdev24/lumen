"""Record the static demo (`make demo-snapshot`).

Indexes the sample documents named in a plan (samples/demo.yaml), asks its questions in
Auto mode and runs its comparisons, against a running Lumen stack. Every answer's events
are recorded with the time they arrived, so the browser can replay the stream at the pace
the model really wrote it. Then every query the UI sends for those documents is run once
and stored, keyed by operation name and variables. The output folder (by default
frontend/public/demo) holds snapshot.json and a copy of each PDF; the static build of the
frontend answers from it with no server and no model (docs/adr/0013-static-recorded-demo.md).
"""

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml
from websockets.exceptions import ConnectionClosed

from app.demo.client import ApiUnavailable, LumenClient
from app.demo.operations import load_operations

SNAPSHOT_VERSION = 1
MODES = frozenset({"VECTOR", "GRAPH_LOCAL", "GRAPH_GLOBAL", "FUSED", "AUTO"})
TERMINAL_EVENTS = frozenset({"ANSWERED", "FAILED"})
# Strings that would reveal folders on the machine that recorded. Nothing in the API
# should carry them, but a provider error message could, so the recorder looks before
# publishing. (Docker's host.docker.internal is the same everywhere: not a leak.)
LEAK_MARKERS = ("/Users/", "/Volumes/", "/home/")
ENTITY_CONCURRENCY = 8
# Waits between attempts at a read while the API or its database is down, in seconds:
# about five minutes, enough for Postgres to restart and recover after a crash.
READ_RETRY_DELAYS = (2.0, 5.0, 10.0, 20.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0)
# The frontend operations the recorder sends; a test checks the frontend still has them.
RECORDER_OPERATIONS = frozenset(
    {
        "AskQuestion",
        "ChatModel",
        "CompareQuestion",
        "ComparisonDetail",
        "DocumentChunks",
        "DocumentGraph",
        "DocumentOverview",
        "Documents",
        "EntityDetail",
        "QuestionDetail",
        "QuestionEvents",
        "QuestionHistory",
        "ReprocessDocument",
        "RunReplay",
    }
)


class InvalidPlan(ValueError):
    pass


class RecordingError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Comparison:
    question: str
    modes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlannedDocument:
    file: str
    ask: tuple[str, ...]
    compare: tuple[Comparison, ...]


@dataclass(frozen=True, slots=True)
class Plan:
    documents: tuple[PlannedDocument, ...]


def load_plan(path: Path) -> Plan:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    documents: list[PlannedDocument] = []
    for entry in raw.get("documents") or []:
        if not isinstance(entry, dict) or not entry.get("file"):
            raise InvalidPlan("every document needs a file")
        ask = tuple(str(q).strip() for q in entry.get("ask") or [] if str(q).strip())
        comparisons: list[Comparison] = []
        for item in entry.get("compare") or []:
            modes = tuple(str(m).upper() for m in item.get("modes") or [])
            if not 2 <= len(modes) <= 4 or not set(modes) <= MODES or len(set(modes)) != len(modes):
                raise InvalidPlan(f"{item.get('question')!r}: compare 2 to 4 distinct modes")
            comparisons.append(Comparison(str(item["question"]).strip(), modes))
        if not ask and not comparisons:
            raise InvalidPlan(f"{entry['file']}: nothing to ask")
        documents.append(PlannedDocument(str(entry["file"]), ask, tuple(comparisons)))
    if not documents:
        raise InvalidPlan("the plan names no documents")
    return Plan(tuple(documents))


def variables_key(variables: dict[str, Any]) -> str:
    """The key of one recorded response. The frontend builds the same string (sorted
    keys, no spaces) to find it."""
    return json.dumps(variables, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Streams(Protocol):
    """Arrival times (ms since the epoch) of a question's events, from its event stream,
    or None once the stream has expired (after 24 hours)."""

    async def event_times(self, question_id: str) -> list[int] | None: ...


class RedisStreams:
    def __init__(self, url: str) -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(url, decode_responses=True)

    async def event_times(self, question_id: str) -> list[int] | None:
        from app.generation.events import question_channel

        entries = await self._redis.xrange(question_channel(uuid.UUID(question_id)))
        # A stream entry id is "<ms since the epoch>-<sequence>".
        return [int(entry_id.split("-")[0]) for entry_id, _fields in entries] or None

    async def aclose(self) -> None:
        await self._redis.aclose()


def _normalize(text: str) -> str:
    return " ".join(text.split()).lower()


def _epoch_ms(iso: str) -> int:
    moment = datetime.fromisoformat(iso)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return round(moment.timestamp() * 1000)


class Api(Protocol):
    async def execute(self, document: str, variables: dict[str, Any] | None = None) -> Any: ...

    def subscribe(
        self, document: str, variables: dict[str, Any] | None = None
    ) -> AsyncIterator[Any]: ...

    async def upload(self, path: Path) -> dict[str, Any]: ...

    async def file(self, document_id: str) -> bytes: ...


@dataclass
class RecordedDocument:
    id: str
    filename: str
    run_id: str
    # When that run finished: an answer recorded before then may cite a graph that the
    # run has since replaced, so it is not reused.
    indexed_at: int = 0
    questions: list[dict[str, str]] = field(default_factory=list)
    comparisons: list[dict[str, Any]] = field(default_factory=list)


class Recorder:
    def __init__(
        self,
        api: Api,
        operations: dict[str, str],
        samples: Path,
        *,
        fresh: frozenset[str] = frozenset(),
        timeout_s: float = 90 * 60,
        poll_s: float = 5.0,
        log: Callable[[str], None] = print,
        clock: Callable[[], float] = time.monotonic,
        streams: Streams | None = None,
        retry_delays: tuple[float, ...] = READ_RETRY_DELAYS,
        reuse_only: bool = False,
    ) -> None:
        self.api = api
        self.operations = operations
        self.samples = samples
        self.fresh = fresh
        self.timeout_s = timeout_s
        self.poll_s = poll_s
        self.log = log
        self.clock = clock
        self.responses: dict[str, dict[str, Any]] = {}
        self.question_events: dict[str, list[dict[str, Any]]] = {}
        self.failed: list[str] = []
        # Answers already recorded in the last 24 hours are reused from their event
        # streams instead of asked again (None: always ask).
        self.streams = streams
        self.reused = 0
        self.retry_delays = retry_delays
        # Build the snapshot from what is already recorded: never index, never ask.
        # Whatever is missing is left out of the demo (and listed in `left_out`).
        self.reuse_only = reuse_only
        self.left_out: list[str] = []

    def _op(self, name: str) -> str:
        try:
            return self.operations[name]
        except KeyError as exc:
            raise RecordingError(f"The frontend has no {name} operation") from exc

    async def _read(self, name: str, variables: dict[str, Any]) -> Any:
        """Run a query, again while the API or its database is down. Only for queries:
        a mutation tried twice could start a second run or ask a question twice."""
        for delay in (*self.retry_delays, None):
            try:
                return await self.api.execute(self._op(name), variables)
            except ApiUnavailable as exc:
                if delay is None:
                    raise RecordingError(
                        f"The API stayed unavailable ({exc}). Is the stack up? "
                        "`docker compose ps` and `docker compose logs postgres` will say."
                    ) from exc
                self.log(f"  the API or its database is unavailable, retrying in {delay:.0f} s")
                await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    async def _query(
        self, name: str, variables: dict[str, Any], *, key: dict[str, Any] | None = None
    ) -> Any:
        data = await self._read(name, variables)
        self.responses.setdefault(name, {})[
            variables_key(key if key is not None else variables)
        ] = data
        return data

    async def _overview(self, document_id: str) -> dict[str, Any]:
        data = await self._read("DocumentOverview", {"id": document_id})
        document: dict[str, Any] | None = data["document"]
        if document is None:
            raise RecordingError(f"Document {document_id} disappeared")
        return document

    # Indexing

    async def _find(self, filename: str) -> str | None:
        data = await self._read("Documents", {})
        return next((str(d["id"]) for d in data["documents"] if d["filename"] == filename), None)

    async def _finished_at(self, run_id: str) -> int:
        """When a run's last event was published, in ms since the epoch."""
        data = await self._read("RunReplay", {"runId": run_id})
        events = (data["run"] or {}).get("events") or []
        return _epoch_ms(events[-1]["at"]) if events else 0

    async def _indexed_document(self, planned: PlannedDocument) -> RecordedDocument | None:
        """The document as its newest run indexed it, if that run succeeded."""
        document_id = await self._find(planned.file)
        if document_id is None:
            return None
        overview = await self._overview(document_id)
        newest = overview["runs"][0] if overview["runs"] else None  # newest first
        if newest is None or newest["status"] != "SUCCEEDED" or not _indexed(overview):
            return None
        run_id = str(newest["id"])
        return RecordedDocument(
            document_id, overview["filename"], run_id, await self._finished_at(run_id)
        )

    async def index(self, planned: PlannedDocument) -> RecordedDocument | None:
        """The document, indexed by its newest run. An indexed document is reused as it
        is: uploading it again would start a new run in the background. With reuse_only,
        None when it is not indexed."""
        if self.reuse_only:
            document = await self._indexed_document(planned)
            if document is None:
                self.left_out.append(f"{planned.file} (not indexed by its newest run)")
                self.log(f"{planned.file}: not indexed, left out")
            else:
                self.log(f"{planned.file}: already indexed, reusing it")
            return document
        path = self.samples / planned.file
        if not path.is_file():
            raise RecordingError(f"{path} does not exist")
        document_id = await self._find(planned.file)
        if document_id is None:
            upload = await self.api.upload(path)
            document_id, run_id = str(upload["document_id"]), str(upload["run_id"])
            self.log(f"{planned.file}: uploaded, indexing (run {run_id})")
        else:
            overview = await self._overview(document_id)
            newest = overview["runs"][0] if overview["runs"] else None  # newest first
            if newest is not None and newest["status"] in {"QUEUED", "RUNNING"}:
                run_id = str(newest["id"])
                self.log(f"{planned.file}: a run is in progress, waiting for it")
            elif (
                planned.file in self.fresh
                or newest is None
                or newest["status"] != "SUCCEEDED"
                or not _indexed(overview)
            ):
                data = await self.api.execute(self._op("ReprocessDocument"), {"id": document_id})
                run_id = str(data["reprocessDocument"]["id"])
                self.log(f"{planned.file}: indexing again (run {run_id})")
            else:
                run_id = str(newest["id"])
                self.log(f"{planned.file}: already indexed, reusing it")
                return RecordedDocument(
                    document_id, overview["filename"], run_id, await self._finished_at(run_id)
                )
        overview = await self._wait_for_run(planned.file, document_id, run_id)
        if not _indexed(overview):
            raise RecordingError(
                f"{planned.file}: indexing ended with status {overview['status']} and graph "
                f"{overview['graphStatus']}. The demo needs both READY (is GRAPH_ENABLED on?)."
            )
        return RecordedDocument(
            document_id, overview["filename"], run_id, await self._finished_at(run_id)
        )

    async def _wait_for_run(self, label: str, document_id: str, run_id: str) -> dict[str, Any]:
        started = self.clock()
        last_note = started
        while True:
            overview = await self._overview(document_id)
            run = next((r for r in overview["runs"] if r["id"] == run_id), None)
            if run is not None and run["status"] in {"SUCCEEDED", "FAILED"}:
                return overview
            now = self.clock()
            if now - started > self.timeout_s:
                raise RecordingError(
                    f"{label}: indexing took more than {self.timeout_s / 60:.0f} min"
                )
            if now - last_note >= 60:
                last_note = now
                self.log(f"{label}: still indexing ({(now - started) / 60:.0f} min)")
            await asyncio.sleep(self.poll_s)

    # Questions

    async def _record_events(self, question_id: str, started: float) -> None:
        events: list[dict[str, Any]] = []
        try:
            async for data in self.api.subscribe(
                self._op("QuestionEvents"), {"questionId": question_id}
            ):
                event = data["questionEvents"]
                events.append({"t": round((self.clock() - started) * 1000), "event": event})
                if event["kind"] in TERMINAL_EVENTS:
                    break
        except (OSError, TimeoutError, ConnectionClosed) as exc:
            # The machine froze long enough for the connection to drop. The answer goes
            # on in the worker; its event stream says when each event arrived.
            self.log(f"  lost the live events ({type(exc).__name__}), waiting for the answer")
            events = await self._events_after_drop(question_id)
        last = events[-1]["event"] if events else {}
        if last.get("kind") == "FAILED":
            self.failed.append(f"{question_id}: {last.get('message')}")
        self.question_events[question_id] = events

    async def _events_after_drop(self, question_id: str) -> list[dict[str, Any]]:
        while True:
            data = await self._read("QuestionDetail", {"id": question_id})
            question = data["question"]
            if question["status"] in TERMINAL_EVENTS:
                break
            await asyncio.sleep(self.poll_s)
        events = await self._from_stream(question_id, question["createdAt"])
        if events is None:
            raise RecordingError(
                f"Question {question_id}: its live events were lost and its event stream "
                "is gone. Run the recorder again: it asks only what is missing."
            )
        return events

    async def _replay_stream(
        self, document: RecordedDocument, question_id: str, created_at: str
    ) -> bool:
        """Record an answered question again from its event stream: the subscription
        replays every event at once, the stream's entry ids say when each arrived."""
        if _epoch_ms(created_at) < document.indexed_at:
            return False
        events = await self._from_stream(question_id, created_at)
        if events is None or events[-1]["event"]["kind"] != "ANSWERED":
            return False
        self.question_events[question_id] = events
        return True

    async def _from_stream(self, question_id: str, created_at: str) -> list[dict[str, Any]] | None:
        """A finished question's events, timed from its Redis stream entry ids."""
        if self.streams is None:
            return None
        times = await self.streams.event_times(question_id)
        if not times:
            return None
        events = []
        async for data in self.api.subscribe(
            self._op("QuestionEvents"), {"questionId": question_id}
        ):
            events.append(data["questionEvents"])
            if events[-1]["kind"] in TERMINAL_EVENTS:
                break
        if not events or len(events) != len(times):
            return None
        start = _epoch_ms(created_at)
        return [
            {"t": max(0, at - start), "event": event}
            for at, event in zip(times, events, strict=True)
        ]

    async def _history(self, document: RecordedDocument) -> list[dict[str, Any]]:
        if self.streams is None:
            return []
        data = await self._read("QuestionHistory", {"documentId": document.id})
        questions: list[dict[str, Any]] = (data["document"] or {}).get("questions") or []
        return questions

    async def _reuse_answer(
        self, document: RecordedDocument, text: str, history: list[dict[str, Any]]
    ) -> bool:
        for q in history:  # newest first
            if (
                q.get("comparisonId") is None
                and _normalize(q["text"]) == _normalize(text)
                and (q.get("route") or {}).get("requested") == "AUTO"
                and q["status"] == "ANSWERED"
                and await self._replay_stream(document, q["id"], q["createdAt"])
            ):
                document.questions.append({"id": q["id"], "text": text})
                self.reused += 1
                self.log(f"  reused: {text}")
                return True
        return False

    async def _reuse_comparison(
        self, document: RecordedDocument, comparison: Comparison, history: list[dict[str, Any]]
    ) -> bool:
        groups: dict[str, list[dict[str, Any]]] = {}
        for q in history:
            if q.get("comparisonId"):
                groups.setdefault(q["comparisonId"], []).append(q)
        for comparison_id, questions in groups.items():  # newest first
            modes = {(q.get("route") or {}).get("requested") or q["mode"] for q in questions}
            if (
                _normalize(questions[0]["text"]) != _normalize(comparison.question)
                or modes != set(comparison.modes)
                or len(questions) != len(comparison.modes)
                or any(q["status"] != "ANSWERED" for q in questions)
            ):
                continue
            data = await self._read("ComparisonDetail", {"id": comparison_id})
            ordered = [str(q["id"]) for q in data["comparison"]["questions"]]
            created = {q["id"]: q["createdAt"] for q in questions}
            if all([await self._replay_stream(document, q, created[q]) for q in ordered]):
                document.comparisons.append(
                    {
                        "id": comparison_id,
                        "text": comparison.question,
                        "modes": list(comparison.modes),
                        "questionIds": ordered,
                    }
                )
                self.reused += len(ordered)
                self.log(f"  reused: {comparison.question}")
                return True
        return False

    async def ask(self, document: RecordedDocument, text: str) -> None:
        started = self.clock()
        data = await self.api.execute(
            self._op("AskQuestion"),
            {
                "documentId": document.id,
                "question": text,
                "strategy": "STRUCTURE",
                "mode": "AUTO",
                "reasoning": False,
            },
        )
        question_id = str(data["askQuestion"]["id"])
        await self._record_events(question_id, started)
        document.questions.append({"id": question_id, "text": text})
        self.log(f"  asked: {text} ({(self.clock() - started):.0f} s)")

    async def compare(self, document: RecordedDocument, comparison: Comparison) -> None:
        started = self.clock()
        data = await self.api.execute(
            self._op("CompareQuestion"),
            {
                "documentId": document.id,
                "question": comparison.question,
                "modes": list(comparison.modes),
                "strategy": "STRUCTURE",
                "reasoning": False,
            },
        )
        result = data["compareQuestion"]
        question_ids = [str(q["id"]) for q in result["questions"]]
        await asyncio.gather(*(self._record_events(q, started) for q in question_ids))
        document.comparisons.append(
            {
                "id": str(result["id"]),
                "text": comparison.question,
                "modes": list(comparison.modes),
                "questionIds": question_ids,
            }
        )
        self.log(f"  compared: {comparison.question} ({(self.clock() - started):.0f} s)")

    # Everything the UI reads

    async def collect(self, document: RecordedDocument) -> None:
        doc = {"id": document.id}
        await self._query("DocumentOverview", doc)
        await self._query("RunReplay", {"runId": document.run_id})
        await self._query("DocumentGraph", doc)
        await self._query("QuestionHistory", {"documentId": document.id})
        counts = await self._read(
            "DocumentChunks", {"id": document.id, "strategy": "STRUCTURE", "limit": 1, "offset": 0}
        )
        for strategy, count_field in (("STRUCTURE", "structureCount"), ("FIXED", "fixedCount")):
            limit = max(1, int(counts["document"][count_field]))
            await self._query(
                "DocumentChunks",
                {"id": document.id, "strategy": strategy, "limit": limit, "offset": 0},
                key={"id": document.id, "strategy": strategy},
            )
        graph = self.responses["DocumentGraph"][variables_key(doc)]["document"]["graph"]
        gate = asyncio.Semaphore(ENTITY_CONCURRENCY)

        async def entity(entity_id: str) -> None:
            async with gate:
                await self._query("EntityDetail", {"id": entity_id})

        await asyncio.gather(*(entity(e["id"]) for e in graph["entities"]))
        question_ids = [q["id"] for q in document.questions] + [
            q for c in document.comparisons for q in c["questionIds"]
        ]
        for question_id in question_ids:
            await self._query("QuestionDetail", {"id": question_id})
        for comparison in document.comparisons:
            await self._query("ComparisonDetail", {"id": comparison["id"]})

    def _trim(self, documents: list[RecordedDocument]) -> None:
        """Keep only what the demo shows: the planned documents, the run that indexed
        each one and the recorded questions, whatever else the database holds."""
        ids = [d.id for d in documents]
        listed = self.responses["Documents"]["{}"]["documents"]
        by_id = {d["id"]: d for d in listed}
        missing = [d.filename for d in documents if d.id not in by_id]
        if missing:
            raise RecordingError(
                f"{', '.join(missing)} not among the newest documents the UI lists. "
                "Record on a stack with fewer documents (make reset deletes them all)."
            )
        self.responses["Documents"]["{}"]["documents"] = [by_id[i] for i in ids]
        for document in documents:
            overview = self.responses["DocumentOverview"][variables_key({"id": document.id})]
            overview["document"]["runs"] = [
                r for r in overview["document"]["runs"] if r["id"] == document.run_id
            ]
            # In the order they were asked, which is the order of the plan.
            order = [q["id"] for q in document.questions] + [
                q for c in document.comparisons for q in c["questionIds"]
            ]
            history = self.responses["QuestionHistory"][variables_key({"documentId": document.id})]
            by_question = {q["id"]: q for q in history["document"]["questions"]}
            if any(q not in by_question for q in order):
                raise RecordingError(
                    f"{document.filename}: the question history the UI reads is too short for "
                    "every recorded question. Ask fewer questions per document."
                )
            history["document"]["questions"] = [by_question[q] for q in order]

    async def run(self, plan: Plan) -> dict[str, Any]:
        documents: list[RecordedDocument] = []
        for planned in plan.documents:
            document = await self.index(planned)
            if document is None:
                continue
            history = await self._history(document)
            for text in planned.ask:
                if await self._reuse_answer(document, text, history):
                    continue
                if self.reuse_only:
                    self.left_out.append(f"{planned.file}: {text}")
                    self.log(f"  not recorded, left out: {text}")
                else:
                    await self.ask(document, text)
            for comparison in planned.compare:
                if await self._reuse_comparison(document, comparison, history):
                    continue
                if self.reuse_only:
                    self.left_out.append(f"{planned.file}: compare {comparison.question}")
                    self.log(f"  not recorded, left out: {comparison.question}")
                else:
                    await self.compare(document, comparison)
            documents.append(document)
        if not documents:
            raise RecordingError("No document of the plan is indexed: nothing to show.")
        self.log("Reading what the UI shows for each document")
        await self._query("Documents", {})
        await self._query("ChatModel", {})
        for document in documents:
            await self.collect(document)
        self._trim(documents)
        return {
            "version": SNAPSHOT_VERSION,
            "recordedAt": datetime.now(UTC).isoformat(timespec="seconds"),
            "documents": [
                {
                    "id": d.id,
                    "filename": d.filename,
                    "runId": d.run_id,
                    "questions": d.questions,
                    "comparisons": d.comparisons,
                }
                for d in documents
            ],
            "responses": self.responses,
            "questionEvents": self.question_events,
        }


def _indexed(overview: dict[str, Any]) -> bool:
    return bool(overview["status"] == "READY" and overview["graphStatus"] == "READY")


def stage_failures(snapshot: dict[str, Any]) -> list[str]:
    """Graph chunks or reports that failed while indexing: the demo still works, with
    a thinner graph, but it is worth knowing before publishing it."""
    lines = []
    names = {d["runId"]: d["filename"] for d in snapshot["documents"]}
    for key, data in snapshot["responses"].get("RunReplay", {}).items():
        run = data["run"]
        for event in run["events"]:
            details = event.get("data") or {}
            for count in ("failed_chunks", "failed_reports"):
                if details.get(count):
                    what = count.removeprefix("failed_").replace("_", " ")
                    errors = "; ".join(details.get("errors") or [])
                    lines.append(
                        f"{names.get(run['id'], key)}: {details[count]} {what} failed ({errors})"
                    )
    return lines


def leaks(text: str) -> list[str]:
    return [marker for marker in LEAK_MARKERS if marker in text]


async def write_output(api: Api, snapshot: dict[str, Any], out: Path) -> Path:
    files = out / "files"
    files.mkdir(parents=True, exist_ok=True)
    keep = set()
    for document in snapshot["documents"]:
        target = files / f"{document['id']}.pdf"
        target.write_bytes(await api.file(document["id"]))
        keep.add(target.name)
    for stale in files.glob("*.pdf"):
        if stale.name not in keep:
            stale.unlink()
    path = out / "snapshot.json"
    path.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return path


async def main_async(args: argparse.Namespace) -> int:
    plan = load_plan(args.plan)
    operations = load_operations(args.operations)
    client = LumenClient(args.api)
    streams = None if args.ask_again else RedisStreams(args.redis)
    try:
        recorder = Recorder(
            client,
            operations,
            args.samples or args.plan.parent,
            fresh=frozenset(args.fresh or ()),
            timeout_s=args.timeout_minutes * 60,
            streams=streams,
            reuse_only=args.reuse_only,
        )
        snapshot = await recorder.run(plan)
        text = json.dumps(snapshot, ensure_ascii=False)
        found = leaks(text)
        if found:
            # Kept beside the output (git ignores it), so nothing has to be asked again.
            args.out.mkdir(parents=True, exist_ok=True)
            rejected = args.out / "snapshot.rejected.json"
            rejected.write_text(text, "utf-8")
            print(
                f"Not published: the snapshot contains {', '.join(found)}, which would reveal "
                f"folders on this machine. The recording is kept in {rejected}; search it "
                "for that text to see which message carries it.",
                file=sys.stderr,
            )
            return 1
        path = await write_output(client, snapshot, args.out)
    finally:
        await client.aclose()
        if streams is not None:
            await streams.aclose()
    size = path.stat().st_size / 1_000_000
    answers = len(snapshot["questionEvents"])
    print(
        f"Wrote {path} ({size:.1f} MB, {answers} recorded answers, "
        f"{recorder.reused} reused from the last 24 hours)"
    )
    if recorder.left_out:
        print("Not recorded, so left out of the demo:", file=sys.stderr)
        for line in recorder.left_out:
            print(f"  {line}", file=sys.stderr)
    for line in stage_failures(snapshot):
        print(f"Warning, indexing: {line}", file=sys.stderr)
    if recorder.failed:
        print("These answers failed and will replay as failures:", file=sys.stderr)
        for line in recorder.failed:
            print(f"  {line}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("plan", type=Path, help="the demo plan, such as samples/demo.yaml")
    parser.add_argument(
        "--operations",
        type=Path,
        default=Path("../frontend/src/graphql/generated/gql.ts"),
        help="the frontend's generated gql.ts",
    )
    parser.add_argument("--out", type=Path, default=Path("../frontend/public/demo"))
    parser.add_argument("--api", default=os.environ.get("LUMEN_API_URL", "http://localhost:8000"))
    parser.add_argument("--samples", type=Path, help="folder of the PDFs (default: the plan's)")
    parser.add_argument(
        "--fresh",
        nargs="+",
        metavar="FILE",
        help="index these documents again (such as saltmarsh-annual-report.pdf) even if "
        "they are indexed; their questions are then asked again",
    )
    parser.add_argument("--timeout-minutes", type=float, default=90.0)
    parser.add_argument(
        "--ask-again",
        action="store_true",
        help="ask every question again, even if it was answered in the last 24 hours",
    )
    parser.add_argument(
        "--reuse-only",
        action="store_true",
        help="build the demo from what is already recorded, with no model call: never "
        "index or ask; documents and questions not recorded are left out",
    )
    parser.add_argument(
        "--redis",
        default=os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
        help="where the event streams of recent answers are",
    )
    args = parser.parse_args(argv)
    if args.reuse_only and (args.fresh or args.ask_again):
        parser.error("--reuse-only asks nothing: it cannot go with --fresh or --ask-again")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
