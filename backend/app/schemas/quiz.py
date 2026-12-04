from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=36)
    # mcq : texte de l'option ; true_false : booléen ; open : texte libre (facultatif)
    # mcq à plusieurs bonnes réponses : liste des textes d'options cochées
    answer: str | bool | list[str] | None = None
    # Questions ouvertes uniquement : auto-évaluation déclarée par l'utilisateur.
    self_assessment: Literal["correct", "incorrect"] | None = None

    @field_validator("answer")
    @classmethod
    def _len(cls, v):
        if isinstance(v, str) and len(v) > 5000:
            raise ValueError("réponse trop longue (5000 caractères max)")
        if isinstance(v, list) and (len(v) > 10 or any(len(s) > 1000 for s in v)):
            raise ValueError("liste de réponses trop longue")
        return v


class AttemptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[AnswerIn] = Field(max_length=100)
    duration_seconds: int = Field(ge=0, le=24 * 3600)
    started_at: datetime | None = None

    @field_validator("answers")
    @classmethod
    def _unique(cls, v: list[AnswerIn]) -> list[AnswerIn]:
        ids = [a.question_id for a in v]
        if len(set(ids)) != len(ids):
            raise ValueError("question_id en double")
        return v


class QuestionResult(BaseModel):
    question_id: str
    position: int
    item_type: str
    status: Literal["correct", "incorrect", "unanswered"]
    is_correct: bool
    self_assessed: bool
    user_answer: Any = None
    correct_answer: Any = None
    explanation: str | None = None


class AttemptSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    generation_id: str
    course_id: str
    score: float  # 0-100 = correct_count / total_count : une non répondue compte comme fausse
    total_count: int
    correct_count: int
    incorrect_count: int
    unanswered_count: int
    self_assessed_count: int
    duration_seconds: int
    started_at: datetime | None
    submitted_at: datetime


class AttemptOut(AttemptSummaryOut):
    results: list[QuestionResult]
