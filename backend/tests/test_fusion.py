import pytest

from app.retrieval.fusion import reciprocal_rank_fusion


def test_items_found_by_both_retrievers_rank_first() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "d", "a"]], k=60)

    assert list(fused)[:2] == ["a", "c"]
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 63)
    assert fused["d"] == pytest.approx(1 / 62)


def test_empty_rankings_give_nothing() -> None:
    assert reciprocal_rank_fusion([[], []]) == {}


def test_a_single_ranking_keeps_its_order() -> None:
    assert list(reciprocal_rank_fusion([["x", "y", "z"]])) == ["x", "y", "z"]
