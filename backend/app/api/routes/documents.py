from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, Query, Request, Response, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.core.deps import CurrentUser, DbSession, SessionFactory, SettingsDep, StorageDep
from app.core.rate_limit import Rule
from app.schemas.common import Page
from app.schemas.document import ChunkOut, DocumentOut
from app.services import document_service
from app.services.upload_validation import UploadRejected, size_limit_for

router = APIRouter(tags=["documents"])

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]
_READ_CHUNK = 1024 * 1024


@router.post("/courses/{course_id}/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    course_id: str,
    request: Request,
    background: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    settings: SettingsDep,
    session_factory: SessionFactory,
    file: UploadFile = File(..., description="Fichier pdf, txt, docx, pptx, image (png, jpg, jpeg, webp), audio (mp3, wav, m4a) ou vidéo (mp4, mov, webm)"),
):
    request.app.state.rate_limiter.check("uploads", user.id, Rule.parse(settings.RATE_LIMIT_UPLOADS),
                                         "Trop d'imports de documents.")
    # Limite distincte par catégorie : documents (MAX_UPLOAD_MB) / médias (MAX_MEDIA_UPLOAD_MB).
    max_bytes = size_limit_for(file.filename, settings.max_upload_bytes, settings.max_media_upload_bytes)
    buf = bytearray()
    while chunk := await file.read(_READ_CHUNK):
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise UploadRejected(f"Fichier trop volumineux (max {max_bytes // (1024 * 1024)} Mo pour ce type de fichier).",
                                 code="file_too_large", status_code=413)
    await file.close()
    # Écriture disque + BD dans le pool de threads pour ne pas bloquer la boucle asyncio.
    doc = await run_in_threadpool(document_service.create_document, db, storage, user, course_id,
                                  file.filename, bytes(buf), settings.max_upload_bytes,
                                  settings.max_media_upload_bytes)
    # Médias et PDF : délai plus long (appels réseau à Gemini) ; autres documents : délai standard.
    sandbox = (request.app.state.media_extraction_sandbox if document_service.needs_long_extraction(doc.extension)
               else request.app.state.extraction_sandbox)
    background.add_task(document_service.process_document, session_factory, storage, doc.id, sandbox)
    return doc


@router.get("/courses/{course_id}/documents", response_model=Page[DocumentOut])
def list_documents(course_id: str, user: CurrentUser, db: DbSession, limit: Limit = 50, offset: Offset = 0):
    items, total = document_service.list_documents(db, user, course_id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, user: CurrentUser, db: DbSession):
    return document_service.get_owned_document(db, user, document_id)


@router.get("/documents/{document_id}/chunks", response_model=Page[ChunkOut])
def list_chunks(document_id: str, user: CurrentUser, db: DbSession, limit: Limit = 50, offset: Offset = 0):
    items, total = document_service.list_chunks(db, user, document_id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, user: CurrentUser, db: DbSession, storage: StorageDep):
    document_service.delete_document(db, storage, user, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
