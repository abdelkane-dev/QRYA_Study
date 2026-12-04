from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response, status

from app.contracts.generation import ItemType
from app.core.deps import CurrentUser, DbSession, SettingsDep
from app.core.rate_limit import Rule
from app.schemas.common import Page
from app.schemas.generation import EngineStatusOut, GenerationCreate, GenerationOut, GenerationSummaryOut
from app.schemas.quiz import AttemptCreate, AttemptOut
from app.services import export_service, generation_service, quiz_service

router = APIRouter(tags=["generations"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


@router.get("/engines", response_model=list[EngineStatusOut])
def list_engines(_: CurrentUser):
    return generation_service.list_engine_statuses()


@router.post("/generations", response_model=GenerationOut, status_code=status.HTTP_201_CREATED)
def create_generation(data: GenerationCreate, request: Request, user: CurrentUser, db: DbSession,
                      settings: SettingsDep):
    # Route synchrone : l'appel moteur (bloquant) s'exécute dans le pool de threads de FastAPI.
    # Une seule génération active par utilisateur et un plafond global : le pool ne peut pas être saturé.
    request.app.state.rate_limiter.check("generations", user.id, Rule.parse(settings.RATE_LIMIT_GENERATIONS),
                                         "Trop de générations demandées.")
    with request.app.state.generation_gate.slot(user.id):
        return generation_service.create_generation(db, settings, user, data)


@router.get("/generations", response_model=Page[GenerationSummaryOut])
def list_generations(
    user: CurrentUser, db: DbSession, limit: Limit = 50, offset: Offset = 0,
    course_id: Annotated[str | None, Query(max_length=36)] = None,
    item_type: ItemType | None = None,
    status_filter: Annotated[Literal["completed", "failed"] | None, Query(alias="status")] = None,
):
    items, total = generation_service.list_generations(
        db, user, limit, offset, course_id, item_type.value if item_type else None, status_filter)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/generations/{generation_id}", response_model=GenerationOut)
def get_generation(generation_id: str, user: CurrentUser, db: DbSession, hide_answers: bool = False):
    return generation_service.get_generation(db, user, generation_id, hide_answers)


@router.get("/generations/{generation_id}/export")
def export_generation(generation_id: str, user: CurrentUser, db: DbSession,
                      format: Literal["csv", "anki", "json"] = "json"):
    gen = generation_service.get_owned_generation(db, user, generation_id)
    content, media_type = export_service.export(gen, format)
    ext = {"csv": "csv", "anki": "txt", "json": "json"}[format]
    filename = export_service.safe_filename(gen, ext)
    return Response(content=content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/generations/{generation_id}/attempts", response_model=AttemptOut,
             status_code=status.HTTP_201_CREATED)
def submit_attempt(generation_id: str, data: AttemptCreate, user: CurrentUser, db: DbSession):
    return quiz_service.submit_attempt(db, user, generation_id, data)
