"""Retrieval metrics against evidence phrases, and aggregation.

A passage "contains" an evidence phrase when the phrase appears in its text, ignoring
case and whitespace. Evidence phrases are exact quotes from the document, so this is a
deterministic check that needs no model and no chunk ids (chunking can change without
breaking the eval set).
"""

import re
import statistics
from collections.abc import Iterable, Sequence

_SPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Collapse whitespace and case, so evidence phrases match across line breaks."""
    return _SPACE.sub(" ", text).strip().casefold()


def evidence_ranks(passages: Sequence[str], evidence: Sequence[str]) -> list[int | None]:
    """For each evidence phrase, the 1-based rank of the first passage containing it."""
    texts = [normalize(p) for p in passages]
    ranks: list[int | None] = []
    for phrase in evidence:
        needle = normalize(phrase)
        ranks.append(next((i for i, t in enumerate(texts, start=1) if needle in t), None))
    return ranks


def recall_at_k(ranks: Sequence[int | None], k: int) -> float:
    """Share of evidence phrases found in the top k passages."""
    if not ranks:
        return 0.0
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks)


def reciprocal_rank(ranks: Sequence[int | None]) -> float:
    """1 / rank of the first passage that contains any evidence; 0 if none does."""
    found = [r for r in ranks if r is not None]
    return 1.0 / min(found) if found else 0.0


def mean(values: Iterable[float | None]) -> float | None:
    """Mean of the values present, or None."""
    present = [v for v in values if v is not None]
    return statistics.fmean(present) if present else None


def median(values: Iterable[float | None]) -> float | None:
    """Median of the values present, or None."""
    present = [v for v in values if v is not None]
    return statistics.median(present) if present else None
