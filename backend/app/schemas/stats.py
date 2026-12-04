from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.quiz import AttemptSummaryOut

# Règle unique : une question non répondue compte comme FAUSSE, pour le score comme pour l'accuracy.
# accuracy = 100 x correct_answers / questions_asked (0-100, null si aucune question posée).
# questions_answered = réponses réellement données ; questions_asked = questions posées (avec non répondues).


class DashboardOut(BaseModel):
    courses_count: int
    documents_count: int
    documents_by_status: dict[str, int]
    generations_count: int
    generations_by_type: dict[str, int]
    flashcards_count: int
    questions_count: int
    attempts_count: int
    average_score: float | None
    best_score: float | None
    questions_answered: int
    questions_asked: int
    correct_answers: int
    accuracy: float | None
    study_seconds: int
    recent_attempts: list[AttemptSummaryOut]


class CourseProgressOut(BaseModel):
    course_id: str
    course_title: str
    attempts_count: int
    questions_answered: int
    questions_asked: int
    correct_answers: int
    accuracy: float | None
    average_score: float | None
    best_score: float | None
    last_score: float | None
    study_seconds: int
    last_attempt_at: datetime | None


class DailyProgressOut(BaseModel):
    day: date
    attempts: int
    average_score: float


class TypeAccuracyOut(BaseModel):
    item_type: str
    answered: int
    asked: int  # questions posées, non répondues comprises (dénominateur de accuracy)
    correct: int
    accuracy: float | None


class ProgressOut(BaseModel):
    courses: list[CourseProgressOut]
    daily: list[DailyProgressOut]
    by_item_type: list[TypeAccuracyOut]
