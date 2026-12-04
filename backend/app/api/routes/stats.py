from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.common import Page
from app.schemas.quiz import AttemptOut, AttemptSummaryOut
from app.schemas.stats import DashboardOut, ProgressOut
from app.services import quiz_service, stats_service

router = APIRouter(tags=["quiz & stats"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


@router.get("/attempts", response_model=Page[AttemptSummaryOut])
def list_attempts(
    user: CurrentUser, db: DbSession, limit: Limit = 50, offset: Offset = 0,
    generation_id: Annotated[str | None, Query(max_length=36)] = None,
    course_id: Annotated[str | None, Query(max_length=36)] = None,
):
    items, total = quiz_service.list_attempts(db, user, limit, offset, generation_id, course_id)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/attempts/{attempt_id}", response_model=AttemptOut)
def get_attempt(attempt_id: str, user: CurrentUser, db: DbSession):
    return quiz_service.get_attempt(db, user, attempt_id)


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(user: CurrentUser, db: DbSession):
    return stats_service.dashboard(db, user)


@router.get("/progress", response_model=ProgressOut)
def progress(user: CurrentUser, db: DbSession, days: Annotated[int, Query(ge=1, le=365)] = 30):
    return stats_service.progress(db, user, days)
