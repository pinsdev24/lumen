"""Grounded answer prompt and citation checking.

Passages are numbered [1]..[n] in the order the retriever ranked them. The model must
cite with those numbers, and every number in the answer is checked against the list: a
citation that points to no passage is reported as invalid instead of being shown as a
source.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.providers.base import ChatMessage
from app.retrieval.search import Candidate

SYSTEM_PROMPT = """\
You answer questions about a single document, using only the numbered passages you are given.

Rules:
- Base every statement on the passages. Do not use outside knowledge.
- After each sentence that uses a passage, cite it with its number in square brackets, \
like [2]. Cite several passages as [1][3]. Only cite numbers that appear in the list.
- If the passages do not contain the answer, say so plainly in one sentence and stop.
- Be concise: a short paragraph, or a short list when the question asks for several items.
- Answer in the language of the question."""

GRAPH_SYSTEM_PROMPT = (
    SYSTEM_PROMPT
    + """
- You also get notes from a knowledge graph built from the document: entities, \
relations and community reports. Use them to connect facts and to see the big picture, \
but cite only the numbered passages, never the notes."""
)

NO_CONTEXT_ANSWER = "I could not find anything in this document that answers the question."

_CITATION = re.compile(r"\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\]")


def format_passage(number: int, candidate: Candidate) -> str:
    """One numbered passage for the prompt, with its section and pages."""
    pages = (
        f"page {candidate.page_start}"
        if candidate.page_start == candidate.page_end
        else f"pages {candidate.page_start}-{candidate.page_end}"
    )
    section = " > ".join(candidate.heading_path)
    header = f"[{number}] ({pages}{', section: ' + section if section else ''})"
    return f"{header}\n{candidate.text.strip()}"


def build_messages(
    question: str, passages: Sequence[Candidate], notes: str = ""
) -> list[ChatMessage]:
    """The user message: graph notes (if any, marked as not citable), the numbered
    passages, then the question."""
    context = "\n\n".join(format_passage(i, c) for i, c in enumerate(passages, start=1))
    graph = f"Knowledge graph notes (do not cite):\n{notes.strip()}\n\n" if notes else ""
    user = f"{graph}Passages:\n\n{context}\n\nQuestion: {question.strip()}"
    return [ChatMessage(role="user", content=user)]


@dataclass(frozen=True, slots=True)
class CitationCheck:
    """The [n] markers found in an answer, split into valid and invalid."""

    cited: list[int]  # valid passage numbers, in order of first appearance
    invalid: list[int]  # numbers that match no passage


def strip_reasoning(answer: str) -> str:
    """The answer without a reasoning model's <think> block. Some models and Ollama
    versions stream their thinking even with think=false; the opening tag is often
    added by the chat template, so only the closing one reaches us."""
    if "</think>" in answer:
        return answer.rsplit("</think>", 1)[1]
    if "<think>" in answer:
        return answer.split("<think>", 1)[0]  # thinking that never finished
    return answer


def check_citations(answer: str, passage_count: int) -> CitationCheck:
    """Citations in the answer itself: passages the model only mentioned while
    reasoning are not counted as cited."""
    cited: list[int] = []
    invalid: list[int] = []
    for match in _CITATION.finditer(strip_reasoning(answer)):
        for part in re.split(r"[,;]", match.group(1)):
            number = int(part)
            bucket = cited if 1 <= number <= passage_count else invalid
            if number not in bucket:
                bucket.append(number)
    return CitationCheck(cited=cited, invalid=invalid)
