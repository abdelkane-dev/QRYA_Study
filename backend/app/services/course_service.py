from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Course, Document, User
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate
from app.storage import FileStorage, StorageError

logger = logging.getLogger("qrya.courses")


def get_owned_course(db: Session, user: User, course_id: str) -> Course:
    # Filtre par user_id : la ressource d'un autre utilisateur répond 404 (pas 403).
    course = db.scalar(select(Course).where(Course.id == course_id, Course.user_id == user.id))
    if course is None:
        raise NotFoundError("Cours introuvable.")
    return course


def _doc_count(db: Session, course_id: str) -> int:
    return db.scalar(select(func.count(Document.id)).where(Document.course_id == course_id)) or 0


def to_out(db: Session, course: Course, doc_count: int | None = None) -> CourseOut:
    out = CourseOut.model_validate(course)
    out.document_count = _doc_count(db, course.id) if doc_count is None else doc_count
    return out


def list_courses(db: Session, user: User, limit: int, offset: int) -> tuple[list[CourseOut], int]:
    total = db.scalar(select(func.count(Course.id)).where(Course.user_id == user.id)) or 0
    counts = (
        select(Document.course_id, func.count(Document.id).label("n"))
        .where(Document.user_id == user.id)
        .group_by(Document.course_id)
        .subquery()
    )
    rows = db.execute(
        select(Course, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.course_id == Course.id)
        .where(Course.user_id == user.id)
        .order_by(Course.created_at.desc(), Course.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [to_out(db, c, n) for c, n in rows], total


def create_course(db: Session, user: User, data: CourseCreate) -> CourseOut:
    course = Course(user_id=user.id, title=data.title, description=data.description)
    db.add(course)
    db.commit()
    return to_out(db, course, 0)


def update_course(db: Session, user: User, course_id: str, data: CourseUpdate) -> CourseOut:
    course = get_owned_course(db, user, course_id)
    fields = data.model_fields_set
    if "title" in fields and data.title is not None:
        course.title = data.title
    if "description" in fields:
        course.description = data.description
    db.commit()
    return to_out(db, course)


def delete_course(db: Session, storage: FileStorage, user: User, course_id: str) -> None:
    course = get_owned_course(db, user, course_id)
    keys = list(db.scalars(select(Document.storage_key).where(Document.course_id == course.id)))
    db.delete(course)
    db.commit()
    for key in keys:
        try:
            storage.delete(key)
        except (StorageError, OSError):
            logger.warning("Fichier non supprimé du stockage (document d'un cours supprimé)")
