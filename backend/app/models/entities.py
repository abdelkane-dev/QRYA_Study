"""Tables de l'application. Chaque ligne métier porte `user_id` pour l'isolation stricte."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow

DOCUMENT_STATUSES = ("uploaded", "processing", "ready", "failed")
GENERATION_STATUSES = ("completed", "failed")
ITEM_TYPES = ("mcq", "true_false", "open", "flashcard", "summary")
ENGINES = ("api", "custom")
DIFFICULTIES = ("easy", "medium", "hard")


def _enum(name: str, values: tuple[str, ...]) -> Enum:
    # VARCHAR + contrainte CHECK : portable PostgreSQL / SQLite, pas de type ENUM natif à migrer.
    return Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def _user_fk() -> Mapped[str]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(120))
    # Incrémenté à la déconnexion / changement de mot de passe : invalide tous les jetons émis.
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Course(IdMixin, TimestampMixin, Base):
    __tablename__ = "courses"

    user_id: Mapped[str] = _user_fk()
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    documents: Mapped[list["Document"]] = relationship(
        back_populates="course", cascade="all, delete-orphan", passive_deletes=True
    )


class Document(IdMixin, TimestampMixin, Base):
    __tablename__ = "documents"

    user_id: Mapped[str] = _user_fk()
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)  # nom nettoyé
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    extension: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(_enum("document_status", DOCUMENT_STATUSES), default="uploaded",
                                        nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(1000))
    page_count: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    course: Mapped[Course] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True,
        order_by="DocumentChunk.chunk_index",
    )


class DocumentChunk(IdMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_doc_index"),)

    user_id: Mapped[str] = _user_fk()
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True,
                                             nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(300))
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    document: Mapped[Document] = relationship(back_populates="chunks")


class Generation(IdMixin, Base):
    __tablename__ = "generations"
    __table_args__ = (Index("ix_generations_user_created", "user_id", "created_at"),)

    user_id: Mapped[str] = _user_fk()
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    item_type: Mapped[str] = mapped_column(_enum("item_type", ITEM_TYPES), nullable=False)
    count_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    difficulty: Mapped[str] = mapped_column(_enum("difficulty", DIFFICULTIES), nullable=False)
    engine: Mapped[str] = mapped_column(_enum("engine_name", ENGINES), nullable=False)
    model: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    section: Mapped[str | None] = mapped_column(String(200))
    document_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(_enum("generation_status", GENERATION_STATUSES), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(1000))
    usage: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    questions: Mapped[list["Question"]] = relationship(
        back_populates="generation", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Question.position",
    )
    flashcards: Mapped[list["Flashcard"]] = relationship(
        back_populates="generation", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Flashcard.position",
    )


class Question(IdMixin, Base):
    """Items mcq / true_false / open, et aussi les fiches `summary` (pas de table dédiée).

    `payload` contient l'item complet validé selon `app/contracts/generation.py`.
    """

    __tablename__ = "questions"

    user_id: Mapped[str] = _user_fk()
    generation_id: Mapped[str] = mapped_column(ForeignKey("generations.id", ondelete="CASCADE"), index=True,
                                               nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    item_type: Mapped[str] = mapped_column(_enum("question_type", ITEM_TYPES), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source_document_id: Mapped[str | None] = mapped_column(String(36))
    source_chunk_id: Mapped[str | None] = mapped_column(String(36))

    generation: Mapped[Generation] = relationship(back_populates="questions")


class Flashcard(IdMixin, Base):
    __tablename__ = "flashcards"

    user_id: Mapped[str] = _user_fk()
    generation_id: Mapped[str] = mapped_column(ForeignKey("generations.id", ondelete="CASCADE"), index=True,
                                               nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    front: Mapped[str] = mapped_column(Text, nullable=False)
    back: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source_document_id: Mapped[str | None] = mapped_column(String(36))
    source_chunk_id: Mapped[str | None] = mapped_column(String(36))

    generation: Mapped[Generation] = relationship(back_populates="flashcards")


class QuizAttempt(IdMixin, Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (Index("ix_quiz_attempts_user_submitted", "user_id", "submitted_at"),)

    user_id: Mapped[str] = _user_fk()
    generation_id: Mapped[str] = mapped_column(ForeignKey("generations.id", ondelete="CASCADE"), index=True,
                                               nullable=False)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)  # pourcentage 0..100
    total_count: Mapped[int] = mapped_column(Integer, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False)
    incorrect_count: Mapped[int] = mapped_column(Integer, nullable=False)
    unanswered_count: Mapped[int] = mapped_column(Integer, nullable=False)
    self_assessed_count: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    details: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class UserProgress(IdMixin, Base):
    """Agrégats par (utilisateur, cours), mis à jour à chaque tentative dans la même transaction."""

    __tablename__ = "user_progress"
    __table_args__ = (UniqueConstraint("user_id", "course_id", name="uq_user_progress_user_course"),)

    user_id: Mapped[str] = _user_fk()
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True, nullable=False)
    attempts_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    questions_answered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct_answers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    best_score: Mapped[float | None] = mapped_column(Float)
    last_score: Mapped[float | None] = mapped_column(Float)
    study_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)


class ApiUsageDaily(IdMixin, Base):
    """Consommation quotidienne (jour UTC) du moteur API par utilisateur : sert au quota par user_id."""

    __tablename__ = "api_usage_daily"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_api_usage_daily_user_day"),)

    user_id: Mapped[str] = _user_fk()
    day: Mapped[date] = mapped_column(Date, nullable=False)
    generations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)
