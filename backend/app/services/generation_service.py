"""Génération : passages → moteur choisi → validation → sauvegarde (questions / flashcards)."""
from __future__ import annotations

import logging
from typing import Any

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts.generation import (
    ContextChunk,
    EngineError,
    GenerationRequest,
    GenerationResult,
    Item,
)
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.redact import redact_paths
from app.models import Document, DocumentChunk, Flashcard, Generation, Question, User
from app.schemas.generation import EngineStatusOut, GenerationCreate, GenerationOut, GenerationSummaryOut
from app.services import integrations, usage_quota
from app.services.course_service import get_owned_course

logger = logging.getLogger("qrya.generation")

_ITEM_ADAPTER = TypeAdapter(Item)
_TYPE_LABELS = {"mcq": "QCM", "true_false": "Vrai/Faux", "open": "Questions ouvertes",
                "flashcard": "Flashcards", "summary": "Résumé"}
_ENGINE_NAMES = ("api", "custom")
_ANSWER_FIELDS = {"correct_answer", "correct_answers", "expected_answer", "key_points", "explanation"}

# Code d'erreur moteur → statut HTTP
_ENGINE_HTTP = {
    "engine_unavailable": 409, "unavailable": 409, "not_configured": 409, "not_trained": 409,
    "model_not_trained": 409, "missing_api_key": 409,
    "timeout": 504, "quota": 429, "quota_exceeded": 429, "rate_limited": 429,
    "invalid_output": 502,
}


class EngineFailure(AppError):
    status_code = 502
    code = "engine_error"


# --- Moteurs -----------------------------------------------------------------------------

def list_engine_statuses() -> list[EngineStatusOut]:
    try:
        statuses = integrations.list_engines()
    except integrations.IntegrationUnavailable:
        return [EngineStatusOut(name=n, available=False, reason="Module des moteurs non installé sur le serveur.")
                for n in _ENGINE_NAMES]
    out = []
    for s in statuses:
        out.append(EngineStatusOut(
            name=str(getattr(s, "name", "?")), available=bool(getattr(s, "available", False)),
            reason=redact_paths(getattr(s, "reason", None)) or None, model=getattr(s, "model", None),
        ))
    return out


def _get_available_engine(name: str):
    try:
        engine = integrations.get_engine(name)
    except integrations.IntegrationUnavailable:
        raise EngineFailure("Le module des moteurs de génération est indisponible sur le serveur.",
                            code="engine_unavailable", status_code=409)
    except (KeyError, ValueError):
        raise EngineFailure(f"Moteur « {name} » inconnu.", code="engine_unavailable", status_code=409)
    except EngineError as exc:
        raise EngineFailure(redact_paths(str(exc))[:500] or f"Moteur « {name} » indisponible.", code="engine_unavailable",
                            status_code=409)
    try:
        available, reason = engine.is_available()
    except Exception:  # noqa: BLE001
        logger.exception("is_available() a échoué pour le moteur %s", name)
        available, reason = False, "vérification de disponibilité impossible"
    if not available:
        reason = redact_paths(reason or "raison non précisée").rstrip(" .")
        raise EngineFailure(f"Moteur « {name} » indisponible : {reason}.",
                            code="engine_unavailable", status_code=409)
    return engine


# --- Passages ----------------------------------------------------------------------------

def _load_context(db: Session, user: User, course_id: str, document_ids: list[str]) -> list[ContextChunk]:
    docs = list(db.scalars(select(Document).where(
        Document.id.in_(document_ids), Document.user_id == user.id, Document.course_id == course_id)))
    found = {d.id: d for d in docs}
    missing = [d for d in document_ids if d not in found]
    if missing:
        raise NotFoundError("Document introuvable dans ce cours.")
    not_ready = [d for d in docs if d.status != "ready"]
    if not_ready:
        raise ConflictError("Certains documents ne sont pas encore prêts (statut différent de « ready »).",
                            code="document_not_ready")
    order = {doc_id: i for i, doc_id in enumerate(document_ids)}
    rows = db.scalars(select(DocumentChunk).where(
        DocumentChunk.document_id.in_(document_ids), DocumentChunk.user_id == user.id))
    rows = sorted(rows, key=lambda c: (order[c.document_id], c.chunk_index))
    return [ContextChunk(chunk_id=c.id, document_id=c.document_id, page=c.page, section=c.section, text=c.text)
            for c in rows if c.text.strip()]


def _sequential_select(chunks: list[ContextChunk], max_chars: int) -> list[ContextChunk]:
    selected, used = [], 0
    for c in chunks:
        if used + len(c.text) > max_chars and selected:
            break
        selected.append(c)
        used += len(c.text)
    return selected


def _select_context(chunks: list[ContextChunk], section: str | None, max_chars: int,
                    warnings: list[str]) -> list[ContextChunk]:
    try:
        selected = integrations.select_chunks(chunks, section, max_chars)
    except integrations.IntegrationUnavailable:
        warnings.append("Module de recherche indisponible : sélection séquentielle des passages.")
        selected = _sequential_select(chunks, max_chars)
    return list(selected)


# --- Validation --------------------------------------------------------------------------

def _prompt_of(item) -> str:
    for attr in ("question", "statement", "front", "heading"):
        val = getattr(item, attr, None)
        if val:
            return str(val)
    return ""


def _basic_checks(result: GenerationResult, request: GenerationRequest) -> GenerationResult:
    """Garde-fous systématiques côté serveur (en plus de app/ai/validation.py)."""
    chunk_ids = {c.chunk_id for c in request.chunks}
    doc_ids = {c.document_id for c in request.chunks}
    kept, seen = [], set()
    dropped = 0
    for item in result.items:
        if item.type != request.item_type.value:
            dropped += 1
            continue
        key = " ".join(_prompt_of(item).lower().split())
        if key and key in seen:
            dropped += 1
            continue
        seen.add(key)
        if item.source is not None and (item.source.document_id not in doc_ids or
                                        (item.source.chunk_id and item.source.chunk_id not in chunk_ids)):
            item = item.model_copy(update={"source": None})
            result.warnings.append("Une source citée par le moteur n'existait pas et a été retirée.")
        kept.append(item)
    if dropped:
        result.warnings.append(f"{dropped} item(s) écarté(s) (type inattendu ou doublon).")
    kept = kept[: request.count]
    if not kept:
        raise EngineError("Le moteur n'a produit aucun item valide.", code="invalid_output")
    return result.model_copy(update={"items": kept})


def _validate(result: GenerationResult, request: GenerationRequest, warnings: list[str]) -> GenerationResult:
    try:
        result = integrations.validate_result(result, request)
    except integrations.IntegrationUnavailable:
        warnings.append("Module de validation avancée indisponible : contrôles de base uniquement.")
    return _basic_checks(result, request)


# --- Orchestration -----------------------------------------------------------------------

def _save_failed(db: Session, gen: Generation, code: str, message: str) -> None:
    gen.status = "failed"
    gen.error_code = code[:50]
    gen.error_message = message[:1000]
    db.add(gen)
    db.commit()


def create_generation(db: Session, settings: Settings, user: User, data: GenerationCreate) -> GenerationOut:
    course = get_owned_course(db, user, data.course_id)
    chunks = _load_context(db, user, course.id, data.document_ids)
    if not chunks:
        raise ConflictError("Aucun passage exploitable dans les documents choisis.", code="no_content")

    engine = _get_available_engine(data.engine)
    warnings: list[str] = []
    selected = _select_context(chunks, data.section, settings.GENERATION_MAX_CONTEXT_CHARS, warnings)
    if not selected:
        raise ConflictError("Aucun passage ne correspond à la section demandée.", code="no_content")

    title = data.title or f"{course.title} — {_TYPE_LABELS[data.item_type.value]}"
    request = GenerationRequest(
        title=title, item_type=data.item_type, count=data.count, difficulty=data.difficulty,
        language=data.language, section=data.section, chunks=selected,
    )
    gen = Generation(
        user_id=user.id, course_id=course.id, title=title[:200], item_type=data.item_type.value,
        count_requested=data.count, difficulty=data.difficulty.value, engine=data.engine,
        language=data.language, section=data.section, document_ids=list(data.document_ids),
        status="failed", usage={}, warnings=[],
    )

    quota_day = usage_quota.reserve_generation(db, settings, user.id) if data.engine == "api" else None

    try:
        raw = engine.generate(request)
        if not isinstance(raw, GenerationResult):
            raw = GenerationResult.model_validate(raw)
        result = _validate(raw, request, warnings)
    except EngineError as exc:
        logger.warning("Échec moteur %s (code=%s)", data.engine, exc.code)
        message = redact_paths(str(exc)) or "Le moteur a échoué."
        _save_failed(db, gen, exc.code, message)
        raise EngineFailure(message[:500], code=exc.code, status_code=_ENGINE_HTTP.get(exc.code, 502))
    except ValidationError:
        logger.warning("Sortie du moteur %s non conforme au contrat", data.engine)
        _save_failed(db, gen, "invalid_output", "La sortie du moteur ne respecte pas le contrat.")
        raise EngineFailure("La sortie du moteur ne respecte pas le contrat.", code="invalid_output")
    except Exception:  # noqa: BLE001 - erreur imprévue d'un moteur : jamais de trace au client
        logger.exception("Erreur inattendue du moteur %s", data.engine)
        _save_failed(db, gen, "engine_error", "Erreur inattendue du moteur.")
        raise EngineFailure("Erreur inattendue du moteur de génération.")

    if quota_day is not None:
        u = result.usage
        usage_quota.record_tokens(db, user.id, quota_day, (u.prompt_tokens or 0) + (u.completion_tokens or 0))

    gen.status = "completed"
    gen.title = (result.title or title)[:200]
    gen.model = (result.model or "")[:200] or None
    gen.usage = result.usage.model_dump(exclude_none=True)
    gen.warnings = [redact_paths(str(w))[:300] for w in (warnings + list(result.warnings))][:30]
    gen.item_count = len(result.items)
    db.add(gen)
    db.flush()
    for pos, item in enumerate(result.items):
        payload = item.model_dump(mode="json")
        src = item.source
        common = dict(user_id=user.id, generation_id=gen.id, position=pos, payload=payload,
                      source_document_id=src.document_id if src else None,
                      source_chunk_id=src.chunk_id if src else None)
        if item.type == "flashcard":
            db.add(Flashcard(front=item.front, back=item.back, **common))
        else:
            db.add(Question(item_type=item.type, prompt=_prompt_of(item), **common))
    db.commit()
    logger.info("Génération %s terminée (moteur=%s, items=%d)", gen.id, data.engine, gen.item_count)
    return get_generation(db, user, gen.id)


# --- Lecture -----------------------------------------------------------------------------

def get_owned_generation(db: Session, user: User, generation_id: str) -> Generation:
    gen = db.scalar(select(Generation).where(Generation.id == generation_id, Generation.user_id == user.id))
    if gen is None:
        raise NotFoundError("Génération introuvable.")
    return gen


def generation_items(db: Session, gen: Generation, hide_answers: bool = False) -> list[dict[str, Any]]:
    rows: list = list(gen.flashcards) if gen.item_type == "flashcard" else list(gen.questions)
    items = []
    for row in sorted(rows, key=lambda r: r.position):
        data = dict(row.payload)
        if hide_answers and data.get("type") in ("mcq", "true_false", "open"):
            data = {k: v for k, v in data.items() if k not in _ANSWER_FIELDS}
        data["id"] = row.id
        data["position"] = row.position
        items.append(data)
    return items


def get_generation(db: Session, user: User, generation_id: str, hide_answers: bool = False) -> GenerationOut:
    gen = get_owned_generation(db, user, generation_id)
    out = GenerationOut.model_validate(gen)
    out.items = generation_items(db, gen, hide_answers)
    return out


def list_generations(db: Session, user: User, limit: int, offset: int, course_id: str | None = None,
                     item_type: str | None = None, status: str | None = None):
    cond = [Generation.user_id == user.id]
    if course_id:
        cond.append(Generation.course_id == course_id)
    if item_type:
        cond.append(Generation.item_type == item_type)
    if status:
        cond.append(Generation.status == status)
    total = db.scalar(select(func.count(Generation.id)).where(*cond)) or 0
    gens = db.scalars(select(Generation).where(*cond).order_by(Generation.created_at.desc(), Generation.id)
                      .limit(limit).offset(offset))
    return [GenerationSummaryOut.model_validate(g) for g in gens], total


def parse_items(gen: Generation) -> list:
    """Items typés (contrat) d'une génération, pour l'export et la correction."""
    rows: list = list(gen.flashcards) if gen.item_type == "flashcard" else list(gen.questions)
    return [(row, _ITEM_ADAPTER.validate_python(row.payload)) for row in sorted(rows, key=lambda r: r.position)]
