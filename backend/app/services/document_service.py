"""Documents : import, stockage privé, traitement en tâche de fond, lecture des passages."""
from __future__ import annotations

import hashlib
import logging
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError
from app.core.redact import redact_paths
from app.core.sandbox import SandboxLimits
from app.models import Document, DocumentChunk, User
from app.models.base import new_id, utcnow
from app.services import integrations
from app.services.course_service import get_owned_course
from app.services.upload_validation import MEDIA_EXTENSIONS, validate_upload
from app.storage import FileStorage, StorageError

logger = logging.getLogger("qrya.documents")

_MAX_ERROR_LEN = 1000
_MAX_CHUNK_TEXT = 20_000


def needs_long_extraction(extension: str) -> bool:
    """Médias : toujours (appels réseau à Gemini). PDF : seulement si Gemini peut lire les pages scannées."""
    if extension in MEDIA_EXTENSIONS:
        return True
    return (extension == "pdf" and (os.environ.get("API_ENGINE_PROVIDER") or "").strip().lower() == "gemini"
            and bool((os.environ.get("API_ENGINE_KEY") or "").strip()))


def get_owned_document(db: Session, user: User, document_id: str) -> Document:
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if doc is None:
        raise NotFoundError("Document introuvable.")
    return doc


def create_document(db: Session, storage: FileStorage, user: User, course_id: str,
                    raw_filename: str | None, data: bytes, max_bytes: int,
                    max_media_bytes: int | None = None) -> Document:
    course = get_owned_course(db, user, course_id)
    vf = validate_upload(raw_filename, data, max_bytes, max_media_bytes)
    doc_id = new_id()
    key = f"{user.id}/{doc_id}.{vf.extension}"  # clé générée côté serveur, jamais le nom fourni
    storage.save(key, data)
    doc = Document(
        id=doc_id, user_id=user.id, course_id=course.id, original_filename=vf.filename, storage_key=key,
        extension=vf.extension, mime_type=vf.mime_type, size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(), status="uploaded", warnings=[],
    )
    db.add(doc)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    logger.info("Document importé (document_id=%s, ext=%s, taille=%d)", doc.id, vf.extension, len(data))
    return doc


def list_documents(db: Session, user: User, course_id: str, limit: int, offset: int) -> tuple[list[Document], int]:
    course = get_owned_course(db, user, course_id)
    cond = (Document.course_id == course.id, Document.user_id == user.id)
    total = db.scalar(select(func.count(Document.id)).where(*cond)) or 0
    docs = list(db.scalars(select(Document).where(*cond).order_by(Document.created_at.desc(), Document.id)
                           .limit(limit).offset(offset)))
    return docs, total


def list_chunks(db: Session, user: User, document_id: str, limit: int, offset: int):
    doc = get_owned_document(db, user, document_id)
    cond = (DocumentChunk.document_id == doc.id, DocumentChunk.user_id == user.id)
    total = db.scalar(select(func.count(DocumentChunk.id)).where(*cond)) or 0
    chunks = list(db.scalars(select(DocumentChunk).where(*cond).order_by(DocumentChunk.chunk_index)
                             .limit(limit).offset(offset)))
    return chunks, total


def delete_document(db: Session, storage: FileStorage, user: User, document_id: str) -> None:
    doc = get_owned_document(db, user, document_id)
    key = doc.storage_key
    db.delete(doc)
    db.commit()
    try:
        storage.delete(key)
    except (StorageError, OSError):
        logger.warning("Fichier non supprimé du stockage (document_id=%s)", document_id)


def _fail(db: Session, doc: Document, message: str) -> None:
    db.rollback()
    doc = db.get(Document, doc.id)
    if doc is None:
        return
    doc.status = "failed"
    doc.error_message = message[:_MAX_ERROR_LEN]
    doc.processed_at = utcnow()
    db.commit()


def _extract(path, extension: str, document_id: str, sandbox: SandboxLimits | None):
    if sandbox is None:
        return integrations.process_file(path, extension, document_id)
    return integrations.process_file_isolated(path, extension, document_id, sandbox)


def process_document(session_factory: sessionmaker[Session], storage: FileStorage, document_id: str,
                     sandbox: SandboxLimits | None = None) -> None:
    """Tâche de fond : extraction → nettoyage → découpage (module doc-pipeline) → passages en base.

    `sandbox` : si fourni, l'extraction tourne dans un sous-processus limité en temps et en mémoire.
    """
    with session_factory() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status not in ("uploaded", "failed"):
            return
        doc.status = "processing"
        doc.error_message = None
        db.commit()

        try:
            with storage.open_local_path(doc.storage_key) as path:
                result = _extract(path, doc.extension, doc.id, sandbox)
        except integrations.IntegrationUnavailable as exc:
            logger.error("Traitement impossible : %s", exc.module)
            _fail(db, doc, "Le module de traitement des documents est indisponible sur le serveur.")
            return
        except StorageError:
            _fail(db, doc, "Fichier introuvable dans le stockage.")
            return
        except Exception as exc:  # noqa: BLE001 - toute erreur doit finir en statut « failed »
            if integrations.is_extraction_error(exc):
                logger.info("Extraction refusée (document_id=%s, code=%s)", document_id, getattr(exc, "code", "?"))
                _fail(db, doc, redact_paths(str(exc)) or "Extraction du texte impossible.")
            else:
                logger.exception("Erreur inattendue pendant le traitement (document_id=%s)", document_id)
                _fail(db, doc, "Erreur interne pendant le traitement du document.")
            return

        try:
            raw_chunks = list(getattr(result, "chunks", []) or [])
            rows = []
            for ch in raw_chunks:
                text = (getattr(ch, "text", "") or "").strip()
                if not text:
                    continue
                section = getattr(ch, "section", None)
                page = getattr(ch, "page", None)
                rows.append(DocumentChunk(
                    user_id=doc.user_id, document_id=doc.id,
                    chunk_index=len(rows),  # renumérotation séquentielle : unicité garantie
                    text=text[:_MAX_CHUNK_TEXT],
                    page=int(page) if isinstance(page, int) else None,
                    section=str(section)[:300] if section else None,
                    char_count=len(text[:_MAX_CHUNK_TEXT]),
                ))
            if not rows:
                _fail(db, doc, "Aucun texte exploitable n'a été trouvé dans ce document.")
                return
            db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
            db.add_all(rows)
            page_count = getattr(result, "page_count", None)
            doc.page_count = page_count if isinstance(page_count, int) else None
            doc.warnings = [str(w)[:300] for w in (getattr(result, "warnings", None) or [])][:20]
            doc.chunk_count = len(rows)
            doc.status = "ready"
            doc.processed_at = utcnow()
            db.commit()
            logger.info("Document prêt (document_id=%s, passages=%d)", doc.id, len(rows))
        except Exception:  # noqa: BLE001
            logger.exception("Erreur d'enregistrement des passages (document_id=%s)", document_id)
            _fail(db, doc, "Erreur interne pendant l'enregistrement des passages.")
