"""Questions: validate, store and queue them."""

import uuid

from arq.connections import ArqRedis
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    AnswerMode,
    ChunkStrategy,
    Document,
    DocumentStatus,
    GraphStatus,
    Question,
)


class InvalidQuestion(ValueError):
    """A question the API refuses, with a message for the user."""

    pass


# Modes that read the knowledge graph. AUTO is not one of them: without a ready graph
# the router answers with vector search and says so.
GRAPH_MODES = frozenset({AnswerMode.GRAPH_LOCAL, AnswerMode.GRAPH_GLOBAL, AnswerMode.FUSED})
MAX_COMPARED = 4


async def _validate(
    session: AsyncSession,
    settings: Settings,
    document_id: uuid.UUID,
    text: str,
    modes: list[AnswerMode],
) -> str:
    text = text.strip()
    if not text:
        raise InvalidQuestion("The question is empty.")
    if len(text) > settings.max_question_chars:
        raise InvalidQuestion(f"Questions are limited to {settings.max_question_chars} characters.")
    document = await session.get(Document, document_id)
    if document is None:
        raise InvalidQuestion("Document not found.")
    if document.status is not DocumentStatus.READY:
        raise InvalidQuestion("The document is still being processed.")
    if GRAPH_MODES.intersection(modes) and document.graph_status is not GraphStatus.READY:
        raise InvalidQuestion(
            f"The knowledge graph is {document.graph_status.value}; graph answers need it ready."
        )
    return text


async def ask(
    session: AsyncSession,
    queue: ArqRedis,
    settings: Settings,
    document_id: uuid.UUID,
    text: str,
    strategy: ChunkStrategy = ChunkStrategy.STRUCTURE,
    mode: AnswerMode = AnswerMode.AUTO,
    reasoning: bool = False,
) -> Question:
    """Store a question and queue the job that answers it. The browser then follows the
    answer over the `questionEvents` subscription."""
    text = await _validate(session, settings, document_id, text, [mode])
    question = Question(
        document_id=document_id, text=text, strategy=strategy, mode=mode, reasoning=reasoning
    )
    session.add(question)
    await session.commit()
    await queue.enqueue_job("answer_question", str(question.id))
    return question


async def compare(
    session: AsyncSession,
    queue: ArqRedis,
    settings: Settings,
    document_id: uuid.UUID,
    text: str,
    modes: list[AnswerMode],
    strategy: ChunkStrategy = ChunkStrategy.STRUCTURE,
    reasoning: bool = False,
) -> list[Question]:
    """Ask the same question once per mode, as one comparison. The answers run as
    separate jobs, so they stream side by side and are timed independently."""
    unique = list(dict.fromkeys(modes))
    if not 2 <= len(unique) <= MAX_COMPARED:
        raise InvalidQuestion(f"Compare between 2 and {MAX_COMPARED} different modes.")
    text = await _validate(session, settings, document_id, text, unique)
    comparison_id = uuid.uuid4()
    questions = [
        Question(
            document_id=document_id,
            text=text,
            strategy=strategy,
            mode=mode,
            comparison_id=comparison_id,
            reasoning=reasoning,
        )
        for mode in unique
    ]
    session.add_all(questions)
    await session.commit()
    for question in questions:
        await queue.enqueue_job("answer_question", str(question.id))
    return questions
