"""End to end against real Postgres: upload, run every stage, query over GraphQL."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import fakeredis
import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.graphql.context import AppResources
from app.config import Settings
from app.db.models import Chunk, Document, DocumentStatus, PipelineRun, RunStatus, StageEvent
from app.main import create_app
from app.pipeline.events import EventKind, Stage
from app.pipeline.publisher import subscribe
from app.services.documents import fail_stale_runs
from app.workers.settings import run_pipeline
from tests.db import db  # noqa: F401  (fixture)
from tests.fakes import FakeEmbedder, FakeQueue
from tests.pdfs import write_sample_pdf

Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(environment="test", storage_dir=str(tmp_path / "uploads"), embed_batch_size=8)


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
async def api(
    db: Sessions,  # noqa: F811
    settings: Settings,
    redis: Redis,
    queue: FakeQueue,
) -> Any:
    app = create_app(settings, use_lifespan=False)
    app.state.resources = AppResources(
        settings=settings,
        redis=redis,
        queue=queue,  # type: ignore[arg-type]
        health_checks={},
        sessions=db,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def upload(api: httpx.AsyncClient, path: Path) -> httpx.Response:
    with path.open("rb") as fh:
        return await api.post("/api/documents", files={"file": (path.name, fh, "application/pdf")})


async def test_upload_queues_one_run_and_deduplicates(
    api: httpx.AsyncClient, queue: FakeQueue, tmp_path: Path
) -> None:
    pdf = write_sample_pdf(tmp_path / "report.pdf")

    first = await upload(api, pdf)
    second = await upload(api, pdf)

    assert first.status_code == 201
    assert first.json()["duplicate"] is False
    assert second.json() == {**first.json(), "duplicate": True}
    assert queue.jobs == [("run_pipeline", (first.json()["run_id"],))]


async def test_upload_rejects_a_file_that_is_not_a_pdf(
    api: httpx.AsyncClient, tmp_path: Path
) -> None:
    fake = tmp_path / "notes.pdf"
    fake.write_text("just text")
    response = await upload(api, fake)
    assert response.status_code == 422
    assert response.json()["detail"] == "The file is not a PDF."


async def test_pipeline_indexes_the_document_and_records_every_event(
    api: httpx.AsyncClient,
    db: Sessions,  # noqa: F811
    settings: Settings,
    redis: Redis,
    tmp_path: Path,
) -> None:
    uploaded = (await upload(api, write_sample_pdf(tmp_path / "guide.pdf", sections=4))).json()
    embedder = FakeEmbedder()

    ok = await run_pipeline(
        {"sessions": db, "redis": redis, "embedder": embedder, "settings": settings},
        uploaded["run_id"],
    )

    assert ok
    async with db() as session:
        document = await session.get(Document, uploaded["document_id"])
        run = await session.get(PipelineRun, uploaded["run_id"])
        rows = await session.execute(select(Chunk.strategy, func.count()).group_by(Chunk.strategy))
        counts = {strategy.value: count for strategy, count in rows}
        unembedded = await session.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))
        )
        persisted = await session.scalar(select(func.count()).select_from(StageEvent))
    assert document is not None and run is not None
    assert document.status is DocumentStatus.READY and document.page_count
    assert run.status is RunStatus.SUCCEEDED and run.finished_at
    assert set(counts) == {"fixed", "structure"} and all(counts.values())
    assert unembedded == 0
    assert all(n <= 8 for n in embedder.calls)

    streamed = [e async for e in subscribe(redis, run.id, block_ms=100)]
    assert persisted == len(streamed)
    parse_kinds = [e.kind for e in streamed if e.stage is Stage.PARSE]
    assert parse_kinds[0] is EventKind.STARTED and parse_kinds[-1] is EventKind.COMPLETED
    assert parse_kinds.count(EventKind.PROGRESS) == document.page_count
    stages_in_order = [e.stage for e in streamed]
    assert stages_in_order == sorted(stages_in_order, key=list(Stage).index)
    completed = {e.stage: e.data for e in streamed if e.kind is EventKind.COMPLETED}
    assert completed[Stage.CHUNK]["structure"]["chunks"] == counts["structure"]
    assert completed[Stage.EXTRACT_GRAPH]["skipped"] is True

    query = """
      query($id: ID!) {
        document(id: $id) {
          status pageCount
          chunkCount(strategy: STRUCTURE)
          chunks(strategy: STRUCTURE, limit: 2) { headingPath pageStart hasEmbedding bboxes }
          runs { status events { stage kind } }
        }
      }
    """
    body = (
        await api.post(
            "/graphql", json={"query": query, "variables": {"id": uploaded["document_id"]}}
        )
    ).json()
    assert "errors" not in body
    doc = body["data"]["document"]
    assert doc["status"] == "READY"
    assert doc["chunkCount"] == counts["structure"]
    assert doc["chunks"][0]["headingPath"][-1] == "Section 1"
    assert doc["chunks"][0]["hasEmbedding"] is True
    assert doc["chunks"][0]["bboxes"][0]["page"] == 1
    assert len(doc["runs"][0]["events"]) == persisted


async def test_a_failing_stage_marks_the_run_and_document_failed(
    api: httpx.AsyncClient,
    db: Sessions,  # noqa: F811
    settings: Settings,
    redis: Redis,
    tmp_path: Path,
) -> None:
    class BrokenEmbedder(FakeEmbedder):
        async def embed(self, texts: Any) -> list[list[float]]:
            raise RuntimeError("Ollama is unreachable")

    uploaded = (await upload(api, write_sample_pdf(tmp_path / "doc.pdf"))).json()

    ok = await run_pipeline(
        {"sessions": db, "redis": redis, "embedder": BrokenEmbedder(), "settings": settings},
        uploaded["run_id"],
    )

    assert not ok
    async with db() as session:
        document = await session.get(Document, uploaded["document_id"])
        run = await session.get(PipelineRun, uploaded["run_id"])
    assert document is not None and document.status is DocumentStatus.FAILED
    assert run is not None and run.status is RunStatus.FAILED


def test_redis_fixture_is_fake(redis: Redis) -> None:
    assert isinstance(redis, fakeredis.FakeAsyncRedis)


async def test_a_run_cut_short_is_still_marked_failed(
    api: httpx.AsyncClient,
    db: Sessions,  # noqa: F811
    settings: Settings,
    redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # When the database stays away while the runner saves an event, the error escapes the
    # runner. The run must still end FAILED, with an event that says where it stopped,
    # or it would show RUNNING forever and the recorder would wait for it forever.
    uploaded = (await upload(api, write_sample_pdf(tmp_path / "guide.pdf"))).json()

    async def cut_short(ctx: Any, handlers: Any) -> bool:
        ctx.current = Stage.EXTRACT_GRAPH
        raise ConnectionError("server closed the connection unexpectedly")

    monkeypatch.setattr("app.workers.settings.execute_pipeline", cut_short)
    with pytest.raises(ConnectionError):
        await run_pipeline(
            {"sessions": db, "redis": redis, "embedder": FakeEmbedder(), "settings": settings},
            uploaded["run_id"],
        )

    async with db() as session:
        run = await session.get(PipelineRun, uploaded["run_id"])
        events = list(await session.scalars(select(StageEvent)))
    assert run is not None and run.status is RunStatus.FAILED and run.finished_at
    [event] = events
    assert (event.stage, event.kind) == ("extract_graph", "failed")
    assert event.message.startswith("Interrupted: ConnectionError")


async def test_worker_start_fails_runs_older_than_the_job_timeout(
    api: httpx.AsyncClient,
    db: Sessions,  # noqa: F811
    tmp_path: Path,
) -> None:
    # A worker killed outright records nothing; the next start clears what it left.
    old = (await upload(api, write_sample_pdf(tmp_path / "old.pdf"))).json()
    recent = (await upload(api, write_sample_pdf(tmp_path / "recent.pdf", sections=4))).json()
    now = datetime.now(UTC)
    async with db() as session:
        for run_id, started in ((old["run_id"], now - timedelta(hours=3)), (recent["run_id"], now)):
            await session.execute(
                update(PipelineRun)
                .where(PipelineRun.id == uuid.UUID(run_id))
                .values(status=RunStatus.RUNNING, started_at=started)
            )
        await session.commit()
        cleared = await fail_stale_runs(session, timedelta(hours=2))

    assert [str(run_id) for run_id in cleared] == [old["run_id"]]
    async with db() as session:
        old_run = await session.get(PipelineRun, uuid.UUID(old["run_id"]))
        recent_run = await session.get(PipelineRun, uuid.UUID(recent["run_id"]))
        document = await session.get(Document, uuid.UUID(old["document_id"]))
    assert old_run is not None and old_run.status is RunStatus.FAILED
    assert recent_run is not None and recent_run.status is RunStatus.RUNNING
    assert document is not None and document.status is DocumentStatus.FAILED
