"""Registre des moteurs : get_engine(name) et list_engines().

Le moteur custom (PyTorch) appartient à un autre module ; il est importé de façon
tolérante : s'il est absent ou non entraîné, il apparaît « indisponible » avec la raison.
"""
from __future__ import annotations

import logging
import threading

from app.ai.base import EngineError, EngineStatus, GenerationEngine, GenerationRequest, GenerationResult

logger = logging.getLogger("qrya.ai.registry")

ENGINE_NAMES = ("api", "custom")
_lock = threading.Lock()
_instances: dict[str, GenerationEngine] = {}


class _UnavailableEngine:
    """Moteur indisponible : le dit clairement, ne produit jamais de contenu."""

    def __init__(self, name: str, reason: str):
        self.name = name
        self._reason = reason

    def is_available(self) -> tuple[bool, str]:
        return False, self._reason

    def generate(self, request: GenerationRequest) -> GenerationResult:
        raise EngineError(self._reason, code="not_configured")


def _build_api() -> GenerationEngine:
    from app.ai.api_engine.engine import ApiEngine

    return ApiEngine()


def _build_custom() -> GenerationEngine:
    try:
        from app.ai.custom_engine.adapter import CustomEngine
    except ImportError as exc:
        return _UnavailableEngine(
            "custom", f"Moteur custom non installé ou dépendances absentes ({exc.__class__.__name__})."
        )
    except Exception as exc:  # adaptateur cassé : ne doit pas faire tomber l'API
        logger.warning("custom engine import failed: %s", exc.__class__.__name__)
        return _UnavailableEngine("custom", f"Moteur custom en erreur au chargement ({exc.__class__.__name__}).")
    try:
        return CustomEngine()
    except Exception as exc:
        logger.warning("custom engine init failed: %s", exc.__class__.__name__)
        return _UnavailableEngine("custom", f"Moteur custom en erreur à l'initialisation ({exc.__class__.__name__}).")


_BUILDERS = {"api": _build_api, "custom": _build_custom}


def get_engine(name: str) -> GenerationEngine:
    """Renvoie le moteur demandé (instance partagée, pour que les quotas soient communs)."""
    builder = _BUILDERS.get(name)
    if builder is None:
        raise EngineError(
            f"Moteur inconnu : {name!r}. Valeurs possibles : {', '.join(ENGINE_NAMES)}.", code="unknown_engine"
        )
    with _lock:
        if name not in _instances:
            _instances[name] = builder()
        return _instances[name]


def reset_registry() -> None:
    """Oublie les instances (tests, rechargement de configuration)."""
    with _lock:
        _instances.clear()


def _status_of(name: str) -> EngineStatus:
    try:
        engine = get_engine(name)
        available, reason = engine.is_available()
    except Exception as exc:  # un moteur défaillant ne casse pas la liste
        return EngineStatus(name=name, available=False, reason=f"Erreur de vérification ({exc.__class__.__name__}).")
    model = getattr(engine, "model", None)
    return EngineStatus(
        name=name,
        available=bool(available),
        reason=None if available else (reason or "Indisponible."),
        model=model if isinstance(model, str) and model else None,
    )


def list_engines() -> list[EngineStatus]:
    return [_status_of(n) for n in ENGINE_NAMES]
