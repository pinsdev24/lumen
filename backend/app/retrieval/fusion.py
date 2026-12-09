"""Reciprocal Rank Fusion (Cormack et al., 2009).

Each ranking contributes 1 / (k + rank) for every item it contains. RRF needs no score
normalisation, so it combines a cosine similarity and a full-text rank, whose scales
have nothing in common, without tuning weights. k = 60 is the value from the paper.
"""

from collections.abc import Hashable, Sequence

DEFAULT_K = 60


def reciprocal_rank_fusion[T: Hashable](
    rankings: Sequence[Sequence[T]], k: int = DEFAULT_K
) -> dict[T, float]:
    """Fuse rankings into one score per item, highest first."""
    scores: dict[T, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return dict(sorted(scores.items(), key=lambda kv: kv[1], reverse=True))
