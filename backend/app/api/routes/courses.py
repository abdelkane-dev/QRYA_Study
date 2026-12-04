from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.core.deps import CurrentUser, DbSession, StorageDep
from app.schemas.common import Page
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate
from app.services import course_service

router = APIRouter(prefix="/courses", tags=["courses"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


@router.get("", response_model=Page[CourseOut])
def list_courses(user: CurrentUser, db: DbSession, limit: Limit = 50, offset: Offset = 0):
    items, total = course_service.list_courses(db, user, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(data: CourseCreate, user: CurrentUser, db: DbSession):
    return course_service.create_course(db, user, data)


@router.get("/{course_id}", response_model=CourseOut)
def get_course(course_id: str, user: CurrentUser, db: DbSession):
    return course_service.to_out(db, course_service.get_owned_course(db, user, course_id))


@router.patch("/{course_id}", response_model=CourseOut)
def update_course(course_id: str, data: CourseUpdate, user: CurrentUser, db: DbSession):
    return course_service.update_course(db, user, course_id, data)


@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: str, user: CurrentUser, db: DbSession, storage: StorageDep):
    course_service.delete_course(db, storage, user, course_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
