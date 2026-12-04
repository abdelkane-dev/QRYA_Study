"""Types communs côté moteurs (le contrat figé reste dans app.contracts.generation)."""
from __future__ import annotations

from pydantic import BaseModel

from app.contracts.generation import (  # noqa: F401  (ré-exportés pour les appelants)
    EngineError,
    GenerationEngine,
    GenerationRequest,
    GenerationResult,
)


class EngineStatus(BaseModel):
    """État d'un moteur, exposé par GET /engines. Ne contient jamais de secret."""

    name: str
    available: bool
    reason: str | None = None  # renseignée si indisponible
    model: str | None = None
