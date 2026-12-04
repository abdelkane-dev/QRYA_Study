"""Point d'accès unique aux modules des autres agents (documents, moteurs IA).

Import paresseux et tolérant : si un module n'est pas encore livré (ou qu'une de ses
dépendances manque), on lève `IntegrationUnavailable` avec un message clair — jamais de
résultat simulé. Les tests remplacent ces fonctions par des faux explicitement déclarés.
"""
from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

from app.contracts.generation import ContextChunk, GenerationRequest, GenerationResult

logger = logging.getLogger("qrya.integrations")


class IntegrationUnavailable(Exception):
    def __init__(self, module: str, cause: Exception | None = None):
        self.module = module
        detail = f" ({type(cause).__name__}: {cause})" if cause else ""
        super().__init__(f"module {module} indisponible{detail}")


def _load(module: str, attr: str) -> Any:
    try:
        mod = importlib.import_module(module)
        return getattr(mod, attr)
    except (ImportError, AttributeError) as exc:
        logger.warning("Intégration indisponible : %s.%s (%s)", module, attr, type(exc).__name__)
        raise IntegrationUnavailable(module, exc) from exc


# --- Pipeline documents (agent doc-pipeline) ---------------------------------------------

def process_file(path: Path, extension: str, document_id: str) -> Any:
    """Renvoie ProcessedDocument(chunks, page_count, warnings) ; lève ExtractionError."""
    return _load("app.documents.processing", "process_file")(path, extension, document_id)


def process_file_isolated(path: Path, extension: str, document_id: str, limits: Any) -> Any:
    """Comme process_file, mais dans un sous-processus limité en temps et en mémoire (core/sandbox)."""
    from app.core.sandbox import SandboxError, run_isolated

    error_cls = _load("app.documents.errors", "ExtractionError")
    try:
        return run_isolated("app.documents.processing:process_file", (Path(path), extension, document_id), limits)
    except SandboxError as exc:
        raise error_cls(exc.message, exc.code) from None


def is_extraction_error(exc: BaseException) -> bool:
    try:
        cls = _load("app.documents.errors", "ExtractionError")
    except IntegrationUnavailable:
        return type(exc).__name__ == "ExtractionError"
    return isinstance(exc, cls)


def select_chunks(chunks: list[ContextChunk], query: str | None, max_chars: int) -> list[ContextChunk]:
    return _load("app.documents.retrieval", "select_chunks")(chunks, query, max_chars)


# --- Moteurs (agents engine-api / ml-model) ------------------------------------------------

def get_engine(name: str) -> Any:
    return _load("app.ai.registry", "get_engine")(name)


def list_engines() -> list[Any]:
    return _load("app.ai.registry", "list_engines")()


def validate_result(result: GenerationResult, request: GenerationRequest) -> GenerationResult:
    return _load("app.ai.validation", "validate_result")(result, request)
