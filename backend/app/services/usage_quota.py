"""Quota quotidien PAR UTILISATEUR du moteur API (générations/jour, tokens/jour), stocké en base.

S'ajoute au plafond global du moteur (API_ENGINE_TOKEN_CAP, app/ai/api_engine/quotas.py).
Jour = jour UTC. Requêtes SQLAlchemy paramétrées uniquement.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import RateLimitedError
from app.models import ApiUsageDaily


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _seconds_until_tomorrow() -> float:
    now = datetime.now(timezone.utc)
    tomorrow = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return (tomorrow - now).total_seconds()


def _row(db: Session, user_id: str, day: date) -> ApiUsageDaily:
    row = db.scalar(select(ApiUsageDaily).where(ApiUsageDaily.user_id == user_id, ApiUsageDaily.day == day))
    if row is not None:
        return row
    db.add(ApiUsageDaily(user_id=user_id, day=day, generations=0, tokens=0))
    try:
        db.commit()
    except IntegrityError:  # créée en parallèle par une autre requête
        db.rollback()
    return db.scalar(select(ApiUsageDaily).where(ApiUsageDaily.user_id == user_id, ApiUsageDaily.day == day))


def _exceeded(what: str) -> RateLimitedError:
    return RateLimitedError(
        f"Quota quotidien du moteur API atteint ({what}). Il se renouvelle à minuit UTC ; "
        "vous pouvez aussi utiliser le moteur perso.",
        retry_after=_seconds_until_tomorrow(), code="user_quota_exceeded")


def reserve_generation(db: Session, settings: Settings, user_id: str) -> date:
    """Réserve une génération API pour aujourd'hui ; lève 429 `user_quota_exceeded` si le quota est atteint."""
    day = _today()
    row = _row(db, user_id, day)
    token_cap = settings.API_QUOTA_TOKENS_PER_DAY
    gen_cap = settings.API_QUOTA_GENERATIONS_PER_DAY
    if token_cap and row.tokens >= token_cap:
        raise _exceeded(f"{token_cap} tokens par jour")
    stmt = update(ApiUsageDaily).where(ApiUsageDaily.id == row.id)
    if gen_cap:
        stmt = stmt.where(ApiUsageDaily.generations < gen_cap)  # contrôle + incrément atomiques
    result = db.execute(stmt.values(generations=ApiUsageDaily.generations + 1, updated_at=datetime.now(timezone.utc)))
    if result.rowcount == 0:
        db.rollback()
        raise _exceeded(f"{gen_cap} générations par jour")
    db.commit()
    return day


def record_tokens(db: Session, user_id: str, day: date, tokens: int) -> None:
    if tokens <= 0:
        return
    db.execute(update(ApiUsageDaily).where(ApiUsageDaily.user_id == user_id, ApiUsageDaily.day == day)
               .values(tokens=ApiUsageDaily.tokens + int(tokens), updated_at=datetime.now(timezone.utc)))
    db.commit()


def usage_today(db: Session, user_id: str) -> tuple[int, int]:
    row = db.scalar(select(ApiUsageDaily).where(ApiUsageDaily.user_id == user_id, ApiUsageDaily.day == _today()))
    return (row.generations, row.tokens) if row else (0, 0)
