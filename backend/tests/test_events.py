from uuid import uuid4

from app.pipeline.events import PIPELINE_ORDER, EventKind, PipelineEvent, Stage, run_channel


def test_run_channel_is_namespaced_per_run() -> None:
    run_id = uuid4()
    assert run_channel(run_id) == f"lumen:run:{run_id}:events"


def test_event_round_trips_through_json() -> None:
    event = PipelineEvent(
        run_id=uuid4(), stage=Stage.EMBED, kind=EventKind.PROGRESS, progress=0.5, data={"n": 3}
    )
    assert PipelineEvent.model_validate_json(event.model_dump_json()) == event


def test_vector_stages_run_before_graph_stages() -> None:
    assert PIPELINE_ORDER.index(Stage.INDEX) < PIPELINE_ORDER.index(Stage.EXTRACT_GRAPH)
    assert len(set(PIPELINE_ORDER)) == len(Stage)
