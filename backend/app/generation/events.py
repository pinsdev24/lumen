"""Events of one question, streamed to the browser while the answer is produced."""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


class QuestionEventKind(enum.StrEnum):
    """What a question event reports."""

    STATUS = "status"  # a step started: routing, retrieving, generating
    ROUTED = "routed"  # the router chose a mode, with its reason
    RETRIEVAL = "retrieval"  # every candidate with its scores
    TOKEN = "token"  # a piece of the answer
    ANSWERED = "answered"  # final answer, citations, timings and usage
    FAILED = "failed"


TERMINAL_KINDS = frozenset({QuestionEventKind.ANSWERED, QuestionEventKind.FAILED})


class QuestionEvent(BaseModel):
    """One event of a question. TOKEN events carry `text`; the others carry `data`."""

    question_id: uuid.UUID
    kind: QuestionEventKind
    message: str = ""
    text: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def question_channel(question_id: uuid.UUID) -> str:
    """Redis stream key holding the events of one question."""
    return f"lumen:question:{question_id}:events"


def is_terminal(event: QuestionEvent) -> bool:
    """A question ends when it is answered or fails."""
    return event.kind in TERMINAL_KINDS
