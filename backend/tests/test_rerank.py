import pytest

from app.retrieval import rerank
from app.retrieval.rerank import FastEmbedReranker, RerankerUnavailable


async def test_a_failed_load_fails_fast_until_the_retry_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts: list[int] = []
    reranker = FastEmbedReranker("missing-model")

    def failing_load() -> None:
        attempts.append(1)
        raise ValueError("Could not load model")

    monkeypatch.setattr(reranker, "_load", failing_load)

    await reranker.warm_up()  # logs, does not raise
    with pytest.raises(RerankerUnavailable, match="Could not load model"):
        await reranker.rerank("q", ["p"])
    assert len(attempts) == 1

    monkeypatch.setattr(rerank, "RETRY_AFTER_SECONDS", 0.0)
    with pytest.raises(RerankerUnavailable):
        await reranker.rerank("q", ["p"])
    assert len(attempts) == 2


async def test_scores_come_from_the_loaded_model(monkeypatch: pytest.MonkeyPatch) -> None:
    class Model:
        def rerank(self, query: str, passages: list[str], batch_size: int = 64) -> list[float]:
            return [float(len(p)) for p in passages]

    reranker = FastEmbedReranker("fake")
    monkeypatch.setattr(reranker, "_load", Model)

    assert await reranker.rerank("q", ["ab", "abcd"]) == [2.0, 4.0]
    assert await reranker.rerank("q", []) == []
