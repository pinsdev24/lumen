import pytest

from app.pipeline.chunking import count_tokens, fixed_chunks, structure_chunks
from app.pipeline.parsing import BBox, TextBlock


def block(text: str, page: int = 1, kind: str = "body", level: int | None = None) -> TextBlock:
    b = TextBlock(text, BBox(page, 10, 10, 100, 20), 11, False)
    if kind == "heading":
        b.kind, b.level = "heading", level
    return b


def words(n: int, prefix: str = "w") -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


def test_fixed_chunks_respect_size_and_overlap() -> None:
    chunks = fixed_chunks([block(words(600))], max_tokens=200, overlap_tokens=40)

    assert all(c.token_count <= 200 for c in chunks)
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert first[-30:] == second[:30]  # 40 tokens of overlap is 30 words
    assert chunks[-1].text.split()[-1] == "w599"
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_fixed_chunks_reject_overlap_larger_than_size() -> None:
    with pytest.raises(ValueError):
        fixed_chunks([block("a b c")], max_tokens=10, overlap_tokens=10)


def test_structure_chunks_follow_sections_and_heading_paths() -> None:
    blocks = [
        block("Guide", kind="heading", level=1),
        block("Install", kind="heading", level=2),
        block(words(30, "i")),
        block("Configure", kind="heading", level=2),
        block(words(30, "c"), page=2),
        block("Appendix", kind="heading", level=1),
        block(words(10, "a"), page=3),
    ]

    chunks = structure_chunks(blocks, max_tokens=400)

    assert [c.heading_path for c in chunks] == [
        ["Guide", "Install"],
        ["Guide", "Configure"],
        ["Appendix"],
    ]
    assert chunks[1].page_start == 2
    assert chunks[1].embedding_input().startswith("Guide > Configure\n\n")


def test_structure_chunks_split_long_sections() -> None:
    blocks = [block("Long", kind="heading", level=1)] + [block(words(150)) for _ in range(4)]

    chunks = structure_chunks(blocks, max_tokens=250)

    assert len(chunks) == 4
    assert all(count_tokens(c.text) <= 250 for c in chunks)
    assert all(c.heading_path == ["Long"] for c in chunks)
