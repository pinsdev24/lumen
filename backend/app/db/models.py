"""Relational schema. Postgres holds documents, chunks (with vectors and full-text),
pipeline runs and their events. The knowledge graph lives in Neo4j and refers back to
chunks by id, so every entity and relation can cite its source passage."""

import enum
import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIMENSIONS = 768


class Base(DeclarativeBase):
    """Declarative base for every table."""

    pass


def _pg_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    """Store a StrEnum as a native Postgres enum of its values."""
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e])


class DocumentStatus(enum.StrEnum):
    """Vector side of a document's lifecycle. READY means it answers vector questions."""

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class RunStatus(enum.StrEnum):
    """Lifecycle of one pipeline run."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ChunkStrategy(enum.StrEnum):
    """How a chunk was cut (see app.pipeline.chunking). Both are stored for every document."""

    FIXED = "fixed"
    STRUCTURE = "structure"


class GraphStatus(enum.StrEnum):
    """Graph side of a document's lifecycle, tracked apart so vector answers never wait for it."""

    PENDING = "pending"
    BUILDING = "building"
    READY = "ready"
    FAILED = "failed"
    SKIPPED = "skipped"


class AnswerMode(enum.StrEnum):
    """Retrieval strategy for a question."""

    AUTO = "auto"  # requested only: the router picks one of the modes below
    VECTOR = "vector"
    GRAPH_LOCAL = "graph_local"
    GRAPH_GLOBAL = "graph_global"
    FUSED = "fused"  # vector and graph local passages, fused with RRF


class QuestionStatus(enum.StrEnum):
    """Lifecycle of one question, mirrored by its STATUS events."""

    QUEUED = "queued"
    RETRIEVING = "retrieving"
    GENERATING = "generating"
    ANSWERED = "answered"
    FAILED = "failed"


class Document(Base):
    """An uploaded PDF. Its SHA-256 is unique, so the same file uploaded twice is one document."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    page_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[DocumentStatus] = mapped_column(
        _pg_enum(DocumentStatus, "document_status"),
        default=DocumentStatus.UPLOADED,
    )
    # The knowledge graph is built after the vector index, so a document can answer
    # vector questions while its graph is still being built (or if building it fails).
    graph_status: Mapped[GraphStatus] = mapped_column(
        _pg_enum(GraphStatus, "graph_status"), default=GraphStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document", cascade="all, delete")
    runs: Mapped[list["PipelineRun"]] = relationship(
        back_populates="document", cascade="all, delete"
    )
    questions: Mapped[list["Question"]] = relationship(
        back_populates="document", cascade="all, delete"
    )


class Chunk(Base):
    """A passage of a document: text, heading path, page boxes for highlights, its
    embedding (pgvector) and a generated tsvector for keyword search."""

    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_document_strategy", "document_id", "strategy", "ordinal"),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    strategy: Mapped[ChunkStrategy] = mapped_column(_pg_enum(ChunkStrategy, "chunk_strategy"))
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    heading_path: Mapped[list[str]] = mapped_column(JSONB, default=list)
    page_start: Mapped[int] = mapped_column(Integer)
    page_end: Mapped[int] = mapped_column(Integer)
    # One bounding box per text span: {"page", "x0", "top", "x1", "bottom"} in PDF points,
    # measured from the top-left corner of the page.
    bboxes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


class PipelineRun(Base):
    """One run of the pipeline over a document, with the chunking settings it used."""

    __tablename__ = "pipeline_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    status: Mapped[RunStatus] = mapped_column(
        _pg_enum(RunStatus, "run_status"),
        default=RunStatus.QUEUED,
    )
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="runs")
    events: Mapped[list["StageEvent"]] = relationship(
        back_populates="run", cascade="all, delete", order_by="StageEvent.id"
    )


class StageEvent(Base):
    """Persisted copy of every pipeline event, used to replay a run step by step."""

    __tablename__ = "stage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True
    )
    stage: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text, default="")
    progress: Mapped[float | None]
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    run: Mapped[PipelineRun] = relationship(back_populates="events")


class Question(Base):
    """A question about one document, with its answer and everything that produced it:
    every retrieval candidate and its scores, the citations, per-step timings and token
    usage. A finished question can be replayed exactly as it was answered."""

    __tablename__ = "questions"
    __table_args__ = (Index("ix_questions_document_created", "document_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    strategy: Mapped[ChunkStrategy] = mapped_column(_pg_enum(ChunkStrategy, "chunk_strategy"))
    mode: Mapped[AnswerMode] = mapped_column(
        _pg_enum(AnswerMode, "answer_mode"), default=AnswerMode.VECTOR
    )
    # The router's decision: requested mode, chosen mode, question type, reason, signals.
    route: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Whether the reader asked the model to think first (only used when it can).
    reasoning: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Questions asked together in compare mode share this id.
    comparison_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    status: Mapped[QuestionStatus] = mapped_column(
        _pg_enum(QuestionStatus, "question_status"), default=QuestionStatus.QUEUED
    )
    answer: Mapped[str] = mapped_column(Text, default="")
    # [{"n": 1, "chunk_id": "..."}] for every valid citation, in order of first use.
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    invalid_citations: Mapped[list[int]] = mapped_column(JSONB, default=list)
    # {"candidates": [...], "reranker": ..., "params": {...}}
    retrieval: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    timings: Mapped[dict[str, float]] = mapped_column(JSONB, default=dict)
    usage: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    document: Mapped[Document] = relationship(back_populates="questions")
