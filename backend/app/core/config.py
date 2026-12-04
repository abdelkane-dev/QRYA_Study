"""Configuration de l'application, lue depuis les variables d'environnement / `.env`.

Aucun secret n'a de valeur par défaut exploitable : en production, l'application refuse
de démarrer si SECRET_KEY est absente ou trop faible.
"""
from __future__ import annotations

import logging
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent

_WEAK_SECRETS = {"", "changeme", "change-me", "secret", "dev", "test", "please-change-me"}
_EXAMPLE_DB_PASSWORDS = ("change-me", "changeme")
_RATE_RULE = re.compile(r"\d{1,9}/\d{1,9}")

logger = logging.getLogger("qrya.config")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_ENV: Literal["development", "test", "production"] = "development"
    APP_NAME: str = "QRYA Study Studio"
    LOG_LEVEL: str = "INFO"

    # Base de données (PostgreSQL via docker-compose ; SQLite local si non renseigné)
    DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'qrya_dev.db').as_posix()}"

    # Auth
    SECRET_KEY: SecretStr = SecretStr("")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=5, le=60 * 24 * 7)

    # HTTP
    CORS_ORIGINS: str = "http://localhost:3000"

    # Upload / stockage privé (hors de tout dossier servi publiquement)
    MAX_UPLOAD_MB: int = Field(default=20, ge=1, le=200)  # documents : pdf, txt, docx, pptx
    # Médias (images, audio, vidéo) : envoyés en ligne à Gemini, dont la requête est limitée à 20 Mo
    # (base64 compris) -> 14 Mo par défaut ; au-delà de MEDIA_INLINE_MAX_MB l'extraction échoue clairement.
    MAX_MEDIA_UPLOAD_MB: int = Field(default=14, ge=1, le=200)
    STORAGE_DIR: Path = BACKEND_DIR / "storage"

    # Génération
    GENERATION_MAX_CONTEXT_CHARS: int = Field(default=12000, ge=1000, le=200000)

    # Moteur API (lu par app/ai ; déclaré ici pour documentation et accès centralisé)
    API_ENGINE_PROVIDER: str | None = None
    API_ENGINE_KEY: SecretStr | None = None
    API_ENGINE_MODEL: str | None = None

    # Anti-abus : limitation de débit (compteurs en mémoire du processus, voir core/rate_limit.py)
    RATE_LIMIT_ENABLED: bool = True
    # IP des proxys de confiance (ex. serveur Next.js) dont on lit X-Forwarded-For
    TRUSTED_PROXIES: str = "127.0.0.1,::1"
    LOGIN_WINDOW_SECONDS: int = Field(default=900, ge=60, le=86_400)
    LOGIN_MAX_FAILURES_PER_EMAIL: int = Field(default=5, ge=0, le=1000)
    LOGIN_MAX_FAILURES_PER_IP: int = Field(default=20, ge=0, le=100_000)
    LOGIN_LOCKOUT_BASE_SECONDS: int = Field(default=60, ge=1, le=86_400)
    LOGIN_LOCKOUT_MAX_SECONDS: int = Field(default=900, ge=1, le=86_400)
    # Format « nombre/secondes » ; « 0/... » désactive la règle
    RATE_LIMIT_REGISTER: str = "10/3600"      # par IP
    RATE_LIMIT_GENERATIONS: str = "30/3600"   # par utilisateur
    RATE_LIMIT_UPLOADS: str = "30/3600"       # par utilisateur

    # Quota quotidien PAR UTILISATEUR du moteur API (stocké en base, 0 = illimité)
    API_QUOTA_GENERATIONS_PER_DAY: int = Field(default=20, ge=0, le=100_000)
    API_QUOTA_TOKENS_PER_DAY: int = Field(default=200_000, ge=0, le=1_000_000_000)

    # Générations simultanées (une par utilisateur ; plafond global pour protéger le pool de threads)
    GENERATION_MAX_CONCURRENT: int = Field(default=4, ge=1, le=64)

    # Extraction des documents : sous-processus avec limite de temps/mémoire
    # auto = subprocess, sauf APP_ENV=test (inline)
    DOCUMENT_EXTRACTION_MODE: Literal["auto", "subprocess", "inline"] = "auto"
    DOCUMENT_EXTRACTION_TIMEOUT_S: int = Field(default=120, ge=5, le=3600)
    DOCUMENT_EXTRACTION_MAX_MEMORY_MB: int = Field(default=1024, ge=0, le=65_536)
    # Délai du sous-processus pour les médias et les PDF scannés (appels réseau à Gemini, plus lents)
    MEDIA_EXTRACTION_TIMEOUT_S: int = Field(default=600, ge=5, le=7200)

    @field_validator("LOG_LEVEL")
    @classmethod
    def _log_level(cls, v: str) -> str:
        v = v.upper()
        if v not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL invalide")
        return v

    @field_validator("RATE_LIMIT_REGISTER", "RATE_LIMIT_GENERATIONS", "RATE_LIMIT_UPLOADS")
    @classmethod
    def _rate_rule(cls, v: str) -> str:
        v = v.strip()
        if not _RATE_RULE.fullmatch(v) or int(v.split("/")[1]) < 1:
            raise ValueError("format attendu « nombre/secondes », ex. 10/3600")
        return v

    @model_validator(mode="after")
    def _check_security(self) -> "Settings":
        key = self.SECRET_KEY.get_secret_value()
        if self.APP_ENV == "production":
            if key.lower() in _WEAK_SECRETS or len(key) < 32 or len(set(key)) < 10:
                raise ValueError("SECRET_KEY absente ou trop faible (32 caractères aléatoires minimum en production)")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS='*' interdit en production")
            if "DATABASE_URL" not in self.model_fields_set or not self.DATABASE_URL.strip():
                raise ValueError("DATABASE_URL obligatoire en production")
            url = self.DATABASE_URL.lower()
            if url.startswith("sqlite"):
                raise ValueError("SQLite interdit en production : utiliser PostgreSQL")
            if any(marker in url for marker in _EXAMPLE_DB_PASSWORDS):
                raise ValueError("DATABASE_URL contient le mot de passe d'exemple de .env.example")
        elif not key:
            # Dev/test : clé éphémère aléatoire (les jetons expirent au redémarrage), jamais une valeur fixe.
            self.SECRET_KEY = SecretStr(secrets.token_urlsafe(48))
            logger.warning("SECRET_KEY non définie : clé aléatoire éphémère utilisée (dev uniquement).")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def max_media_upload_bytes(self) -> int:
        return self.MAX_MEDIA_UPLOAD_MB * 1024 * 1024

    @property
    def max_any_upload_bytes(self) -> int:
        return max(self.max_upload_bytes, self.max_media_upload_bytes)

    @property
    def trusted_proxies(self) -> frozenset[str]:
        return frozenset(p.strip() for p in self.TRUSTED_PROXIES.split(",") if p.strip())

    @property
    def extraction_in_subprocess(self) -> bool:
        if self.DOCUMENT_EXTRACTION_MODE == "auto":
            return self.APP_ENV != "test"
        return self.DOCUMENT_EXTRACTION_MODE == "subprocess"


@lru_cache
def get_settings() -> Settings:
    return Settings()
