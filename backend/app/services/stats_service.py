"""Statistiques calculées uniquement depuis la base réelle (jamais de chiffres fictifs)."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Course, Document, Flashcard, Generation, Question, QuizAttempt, User, UserProgress
from app.models.base import utcnow
from app.schemas.quiz import AttemptSummaryOut
from app.schemas.stats import (
    CourseProgressOut,
    DailyProgressOut,
    DashboardOut,
    ProgressOut,
    TypeAccuracyOut,
)


# RÈGLE UNIQUE (score et accuracy) : une question non répondue compte comme fausse.
#   score    = 100 x correctes / questions posées, par tentative
#   accuracy = 100 x correctes / questions posées, cumulé (posées = correctes + incorrectes + non répondues)
# `questions_answered` reste le nombre de réponses réellement données (correctes + incorrectes).


def _ratio(num: int, den: int) -> float | None:
    return round(100.0 * num / den, 2) if den else None


def _count(db: Session, col, *cond) -> int:
    return db.scalar(select(func.count(col)).where(*cond)) or 0


def dashboard(db: Session, user: User) -> DashboardOut:
    uid = user.id
    docs_by_status = {s: n for s, n in db.execute(
        select(Document.status, func.count(Document.id)).where(Document.user_id == uid).group_by(Document.status))}
    gens_by_type = {t: n for t, n in db.execute(
        select(Generation.item_type, func.count(Generation.id))
        .where(Generation.user_id == uid, Generation.status == "completed").group_by(Generation.item_type))}
    agg = db.execute(select(
        func.count(QuizAttempt.id), func.avg(QuizAttempt.score), func.max(QuizAttempt.score),
        func.coalesce(func.sum(QuizAttempt.correct_count), 0),
        func.coalesce(func.sum(QuizAttempt.incorrect_count), 0),
        func.coalesce(func.sum(QuizAttempt.unanswered_count), 0),
        func.coalesce(func.sum(QuizAttempt.duration_seconds), 0),
    ).where(QuizAttempt.user_id == uid)).one()
    n_attempts, avg_score, best, correct, incorrect, unanswered, seconds = agg
    asked = int(correct) + int(incorrect) + int(unanswered)
    recent = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == uid)
                        .order_by(QuizAttempt.submitted_at.desc()).limit(5))
    return DashboardOut(
        courses_count=_count(db, Course.id, Course.user_id == uid),
        documents_count=sum(docs_by_status.values()),
        documents_by_status={s: docs_by_status.get(s, 0) for s in ("uploaded", "processing", "ready", "failed")},
        generations_count=sum(gens_by_type.values()),
        generations_by_type=gens_by_type,
        flashcards_count=_count(db, Flashcard.id, Flashcard.user_id == uid),
        questions_count=_count(db, Question.id, Question.user_id == uid, Question.item_type != "summary"),
        attempts_count=n_attempts,
        average_score=round(float(avg_score), 2) if avg_score is not None else None,
        best_score=float(best) if best is not None else None,
        questions_answered=int(correct) + int(incorrect),
        questions_asked=asked,
        correct_answers=int(correct),
        accuracy=_ratio(int(correct), asked),
        study_seconds=int(seconds),
        recent_attempts=[AttemptSummaryOut.model_validate(a) for a in recent],
    )


def progress(db: Session, user: User, days: int = 30) -> ProgressOut:
    uid = user.id
    rows = db.execute(select(UserProgress, Course.title).join(Course, Course.id == UserProgress.course_id)
                      .where(UserProgress.user_id == uid, Course.user_id == uid)
                      .order_by(UserProgress.last_attempt_at.desc())).all()
    asked_by_course = {cid: int(n) for cid, n in db.execute(
        select(QuizAttempt.course_id, func.coalesce(func.sum(
            QuizAttempt.correct_count + QuizAttempt.incorrect_count + QuizAttempt.unanswered_count), 0))
        .where(QuizAttempt.user_id == uid).group_by(QuizAttempt.course_id))}
    courses = [CourseProgressOut(
        course_id=p.course_id, course_title=title, attempts_count=p.attempts_count,
        questions_answered=p.questions_answered, questions_asked=asked_by_course.get(p.course_id, 0),
        correct_answers=p.correct_answers,
        accuracy=_ratio(p.correct_answers, asked_by_course.get(p.course_id, 0)),
        average_score=round(p.total_score / p.attempts_count, 2) if p.attempts_count else None,
        best_score=p.best_score, last_score=p.last_score, study_seconds=p.study_seconds,
        last_attempt_at=p.last_attempt_at,
    ) for p, title in rows]

    since = utcnow() - timedelta(days=days)
    attempts = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == uid, QuizAttempt.submitted_at >= since))
    per_day: dict = defaultdict(list)
    per_type: dict = defaultdict(lambda: [0, 0, 0])  # [répondues, correctes, posées]
    for a in attempts:
        per_day[a.submitted_at.date()].append(a.score)
        for d in a.details:
            status = d.get("status")
            if status in ("correct", "incorrect", "unanswered"):
                per_type[d["item_type"]][2] += 1
                per_type[d["item_type"]][0] += status != "unanswered"
                per_type[d["item_type"]][1] += status == "correct"
    daily = [DailyProgressOut(day=day, attempts=len(s), average_score=round(sum(s) / len(s), 2))
             for day, s in sorted(per_day.items())]
    by_type = [TypeAccuracyOut(item_type=t, answered=a, asked=n, correct=c, accuracy=_ratio(c, n))
               for t, (a, c, n) in sorted(per_type.items())]
    return ProgressOut(courses=courses, daily=daily, by_item_type=by_type)
