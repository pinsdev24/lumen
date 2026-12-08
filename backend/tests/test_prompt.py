import uuid

from app.generation.prompt import build_messages, check_citations
from app.retrieval.search import Candidate


def candidate(text: str, page: int, heading: list[str]) -> Candidate:
    return Candidate(
        chunk_id=uuid.uuid4(),
        ordinal=0,
        text=text,
        heading_path=heading,
        page_start=page,
        page_end=page,
        bboxes=[],
    )


def test_passages_are_numbered_with_page_and_section() -> None:
    [message] = build_messages(
        "  What is RRF? ",
        [candidate("RRF merges rankings.", 2, ["Methods", "Fusion"]), candidate("Other.", 5, [])],
    )

    assert message.role == "user"
    assert "[1] (page 2, section: Methods > Fusion)\nRRF merges rankings." in message.content
    assert "[2] (page 5)\nOther." in message.content
    assert message.content.endswith("Question: What is RRF?")


def test_citations_are_checked_against_the_passage_count() -> None:
    check = check_citations("A [2]. B [1][2]. C [1, 3]. D [7]. Year [2024].", passage_count=3)

    assert check.cited == [2, 1, 3]
    assert check.invalid == [7]


def test_four_digit_brackets_are_not_citations() -> None:
    assert check_citations("In [2024] it grew.", passage_count=3).invalid == []
