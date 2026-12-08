"""Questions: validate, store and queue them."""

import uuid

from arq.connections import ArqRedis
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import ChunkStrategy, Document, DocumentStatus, Question


class InvalidQuestion(ValueError):
    pass


async def ask(
    session: AsyncSession,
    queue: ArqRedis,
    settings: Settings,
    document_id: uuid.UUID,
    text: str,
    strategy: ChunkStrategy = ChunkStrategy.STRUCTURE,
) -> Question:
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

    question = Question(document_id=document_id, text=text, strategy=strategy)
    session.add(question)
    await session.commit()
    await queue.enqueue_job("answer_question", str(question.id))
    return question
