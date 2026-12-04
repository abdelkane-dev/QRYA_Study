"""Tentatives de quiz : correction CÔTÉ SERVEUR, score, historique, progression."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models import QuizAttempt, User, UserProgress
from app.models.base import utcnow
from app.schemas.quiz import AnswerIn, AttemptCreate, AttemptOut, AttemptSummaryOut, QuestionResult
from app.services.generation_service import get_owned_generation, parse_items

QUIZ_TYPES = ("mcq", "true_false", "open")
_TRUE = {"true", "vrai", "1", "yes", "oui"}
_FALSE = {"false", "faux", "0", "no", "non"}


def _to_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in _TRUE:
            return True
        if v in _FALSE:
            return False
    return None


def grade_item(item, answer: AnswerIn | None) -> tuple[str, bool, object, object]:
    """Renvoie (statut, auto_évalué, réponse_utilisateur, bonne_réponse)."""
    if item.type == "mcq":
        given = answer.answer if answer else None
        if item.multiple:
            # Plusieurs bonnes réponses : tout-ou-rien (il faut cocher exactement les bonnes).
            expected = [a.strip() for a in item.correct_answers]
            if isinstance(given, str):
                given = [given]
            if not isinstance(given, list) or not any(isinstance(g, str) and g.strip() for g in given):
                return "unanswered", False, None, expected
            chosen = [g.strip() for g in given if isinstance(g, str) and g.strip()]
            ok = {c.casefold() for c in chosen} == {e.casefold() for e in expected}
            return ("correct" if ok else "incorrect"), False, chosen, expected
        correct = item.correct_answer.strip()
        if isinstance(given, list) and len(given) == 1:
            given = given[0]
        if not isinstance(given, str) or not given.strip():
            return "unanswered", False, None, correct
        ok = given.strip().casefold() == correct.casefold()
        return ("correct" if ok else "incorrect"), False, given, correct
    if item.type == "true_false":
        given = _to_bool(answer.answer) if answer else None
        if given is None:
            return "unanswered", False, None, item.correct_answer
        return ("correct" if given == item.correct_answer else "incorrect"), False, given, item.correct_answer
    # open : pas de correction automatique fiable → auto-évaluation déclarée par l'utilisateur
    given = answer.answer if answer and isinstance(answer.answer, str) else None
    if answer is None or answer.self_assessment is None:
        return "unanswered", False, given, item.expected_answer
    return answer.self_assessment, True, given, item.expected_answer


def submit_attempt(db: Session, user: User, generation_id: str, data: AttemptCreate) -> AttemptOut:
    gen = get_owned_generation(db, user, generation_id)
    if gen.status != "completed":
        raise ConflictError("Cette génération a échoué : aucun quiz disponible.", code="generation_failed")
    if gen.item_type not in QUIZ_TYPES:
        raise ConflictError("Cette génération n'est pas un quiz (flashcards ou résumé).", code="not_a_quiz")

    items = parse_items(gen)
    by_id = {row.id: (row, item) for row, item in items}
    unknown = [a.question_id for a in data.answers if a.question_id not in by_id]
    if unknown:
        raise ValidationAppError("Réponse à une question qui n'appartient pas à ce quiz.", code="unknown_question")
    answers = {a.question_id: a for a in data.answers}

    results: list[QuestionResult] = []
    for row, item in items:
        status, self_assessed, given, correct = grade_item(item, answers.get(row.id))
        results.append(QuestionResult(
            question_id=row.id, position=row.position, item_type=item.type, status=status,
            is_correct=status == "correct", self_assessed=self_assessed, user_answer=given,
            correct_answer=correct, explanation=item.explanation,
        ))

    total = len(results)
    correct_n = sum(r.status == "correct" for r in results)
    incorrect_n = sum(r.status == "incorrect" for r in results)
    unanswered_n = sum(r.status == "unanswered" for r in results)
    score = round(100.0 * correct_n / total, 2) if total else 0.0
    now = utcnow()
    started = data.started_at if data.started_at and data.started_at <= now else None

    attempt = QuizAttempt(
        user_id=user.id, generation_id=gen.id, course_id=gen.course_id, score=score, total_count=total,
        correct_count=correct_n, incorrect_count=incorrect_n, unanswered_count=unanswered_n,
        self_assessed_count=sum(r.self_assessed for r in results), duration_seconds=data.duration_seconds,
        details=[r.model_dump(mode="json") for r in results], started_at=started, submitted_at=now,
    )
    db.add(attempt)
    _update_progress(db, user.id, gen.course_id, attempt)
    db.commit()
    return to_out(attempt)


def _update_progress(db: Session, user_id: str, course_id: str, attempt: QuizAttempt) -> None:
    prog = db.scalar(select(UserProgress).where(UserProgress.user_id == user_id,
                                                UserProgress.course_id == course_id))
    if prog is None:
        prog = UserProgress(user_id=user_id, course_id=course_id, attempts_count=0, questions_answered=0,
                            correct_answers=0, total_score=0.0, study_seconds=0)
        db.add(prog)
    prog.attempts_count += 1
    prog.questions_answered += attempt.correct_count + attempt.incorrect_count
    prog.correct_answers += attempt.correct_count
    prog.total_score += attempt.score
    prog.best_score = attempt.score if prog.best_score is None else max(prog.best_score, attempt.score)
    prog.last_score = attempt.score
    prog.study_seconds += attempt.duration_seconds
    prog.last_attempt_at = attempt.submitted_at


def to_out(attempt: QuizAttempt) -> AttemptOut:
    base = AttemptSummaryOut.model_validate(attempt).model_dump()
    return AttemptOut(**base, results=[QuestionResult.model_validate(d) for d in attempt.details])


def get_attempt(db: Session, user: User, attempt_id: str) -> AttemptOut:
    attempt = db.scalar(select(QuizAttempt).where(QuizAttempt.id == attempt_id, QuizAttempt.user_id == user.id))
    if attempt is None:
        raise NotFoundError("Tentative introuvable.")
    return to_out(attempt)


def list_attempts(db: Session, user: User, limit: int, offset: int, generation_id: str | None = None,
                  course_id: str | None = None):
    cond = [QuizAttempt.user_id == user.id]
    if generation_id:
        cond.append(QuizAttempt.generation_id == generation_id)
    if course_id:
        cond.append(QuizAttempt.course_id == course_id)
    total = db.scalar(select(func.count(QuizAttempt.id)).where(*cond)) or 0
    rows = db.scalars(select(QuizAttempt).where(*cond)
                      .order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id).limit(limit).offset(offset))
    return [AttemptSummaryOut.model_validate(a) for a in rows], total
