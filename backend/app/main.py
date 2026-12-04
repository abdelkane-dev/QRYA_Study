"""Point d'entrée FastAPI de QRYA Study Studio.

Lancer en dev : `uvicorn app.main:app --reload` depuis `backend/`.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.db import build_engine, build_sessionmaker
from app.core.errors import register_error_handlers
from app.core.middleware import AccessLogMiddleware, BodySizeLimitMiddleware
from app.core.rate_limit import GenerationGate, LoginGuard, MemoryRateLimitStore, RateLimiter
from app.core.sandbox import SandboxLimits
from app.storage import LocalFileStorage


def _setup_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("qrya").setLevel(level)


def create_app(settings: Settings | None = None, *, create_tables: bool = False) -> FastAPI:
    settings = settings or get_settings()
    _setup_logging(settings.LOG_LEVEL)

    is_prod = settings.APP_ENV == "production"
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )
    engine = build_engine(settings.DATABASE_URL)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = build_sessionmaker(engine)
    app.state.storage = LocalFileStorage(settings.STORAGE_DIR)

    # Anti-abus (compteurs en mémoire, propres à cette instance d'application)
    store = MemoryRateLimitStore()
    app.state.rate_limiter = RateLimiter(store, enabled=settings.RATE_LIMIT_ENABLED)
    app.state.login_guard = LoginGuard(
        store, window_s=settings.LOGIN_WINDOW_SECONDS, max_per_email=settings.LOGIN_MAX_FAILURES_PER_EMAIL,
        max_per_ip=settings.LOGIN_MAX_FAILURES_PER_IP, base_lock_s=settings.LOGIN_LOCKOUT_BASE_SECONDS,
        max_lock_s=settings.LOGIN_LOCKOUT_MAX_SECONDS, enabled=settings.RATE_LIMIT_ENABLED)
    app.state.generation_gate = GenerationGate(settings.GENERATION_MAX_CONCURRENT)
    app.state.extraction_sandbox = (
        SandboxLimits(settings.DOCUMENT_EXTRACTION_TIMEOUT_S, settings.DOCUMENT_EXTRACTION_MAX_MEMORY_MB)
        if settings.extraction_in_subprocess else None)
    app.state.media_extraction_sandbox = (
        SandboxLimits(max(settings.MEDIA_EXTRACTION_TIMEOUT_S, settings.DOCUMENT_EXTRACTION_TIMEOUT_S),
                      settings.DOCUMENT_EXTRACTION_MAX_MEMORY_MB)
        if settings.extraction_in_subprocess else None)

    if create_tables:  # tests uniquement ; en dev/prod : `alembic upgrade head`
        from app.models import Base

        Base.metadata.create_all(engine)

    register_error_handlers(app)
    # Ordre : le dernier ajouté est le plus externe → AccessLog > CORS > limite de taille.
    # CORS enveloppe la limite pour que le navigateur puisse lire une réponse 413.
    app.add_middleware(BodySizeLimitMiddleware, upload_limit=settings.max_any_upload_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # auth par en-tête Bearer, pas de cookie
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition", "Retry-After"],
    )
    app.add_middleware(AccessLogMiddleware)
    app.include_router(api_router)

    @app.get("/api/v1/health", tags=["system"])
    def health():
        return {"status": "ok"}

    return app


def _load_env_files() -> None:
    """Copie `.env` dans os.environ (sans écraser l'existant) : les moteurs (app/ai) lisent os.environ."""
    from dotenv import load_dotenv

    from app.core.config import BACKEND_DIR, ROOT_DIR

    for path in (ROOT_DIR / ".env", BACKEND_DIR / ".env"):
        if path.is_file():
            load_dotenv(path, override=False)


def __getattr__(name: str):
    # `app` créé à la demande (uvicorn app.main:app) : importer le module ne lit pas la config.
    if name == "app":
        global app
        _load_env_files()
        app = create_app()
        return app
    raise AttributeError(name)
