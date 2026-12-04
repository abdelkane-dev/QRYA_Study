"""Configuration du moteur API, lue dans les variables d'environnement.

La clé n'est jamais loguée ni renvoyée : `repr=False` + `public_summary()` sans clé.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Callable, Mapping
from urllib.parse import urlparse

PROVIDERS = ("anthropic", "openai_compatible", "gemini")
DEFAULT_BASE_URLS = {
    "anthropic": "https://api.anthropic.com",
    "openai_compatible": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com",
}
# Identifiant de modèle Gemini : mis dans le chemin de l'URL, donc strictement borné (pas de « / », « ? », « : »).
_GEMINI_MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class ApiEngineConfig:
    provider: str = "anthropic"
    api_key: str = field(default="", repr=False)
    model: str = ""
    base_url: str = ""
    timeout_s: float = 60.0
    max_retries: int = 2  # tentatives supplémentaires sur 429/5xx/timeout (plafonné à 5)
    requests_per_minute: int = 30  # 0 = illimité
    token_cap: int = 1_000_000  # plafond cumulé de tokens (processus en cours), 0 = illimité
    max_output_tokens: int = 4096
    batch_size: int = 10  # items max par appel
    max_prompt_chars: int = 60_000
    price_in_per_mtok: float | None = None  # USD / million de tokens, optionnel
    price_out_per_mtok: float | None = None
    problems: tuple[str, ...] = ()

    def check(self) -> tuple[bool, str]:
        """(configuré, raison). Ne contient jamais la clé."""
        if self.problems:
            return False, "Configuration invalide : " + " ; ".join(self.problems)
        if not self.api_key:
            return False, "Moteur API non configuré : API_ENGINE_KEY est absente."
        if not self.model:
            return False, "Moteur API non configuré : API_ENGINE_MODEL est absent."
        return True, ""

    def public_summary(self) -> dict:
        return {
            "provider": self.provider,
            "model": self.model or None,
            "base_url": self.base_url,
            "key_configured": bool(self.api_key),
            "timeout_s": self.timeout_s,
            "max_retries": self.max_retries,
            "requests_per_minute": self.requests_per_minute,
            "token_cap": self.token_cap,
        }

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "ApiEngineConfig":
        env = os.environ if env is None else env
        problems: list[str] = []

        def get(name: str) -> str:
            return (env.get(name) or "").strip()

        def number(name: str, default, lo, hi, cast: Callable):
            raw = get(name)
            if not raw:
                return default
            try:
                value = cast(raw)
            except ValueError:
                problems.append(f"{name} doit être un nombre")
                return default
            if not (lo <= value <= hi):
                problems.append(f"{name} doit être entre {lo} et {hi}")
                return default
            return value

        provider = (get("API_ENGINE_PROVIDER") or "anthropic").lower()
        if provider not in PROVIDERS:
            problems.append(f"API_ENGINE_PROVIDER doit valoir {' ou '.join(PROVIDERS)}")
            provider = "anthropic"

        base_url = (get("API_ENGINE_BASE_URL") or DEFAULT_BASE_URLS[provider]).rstrip("/")
        parsed = urlparse(base_url)
        https_ok = parsed.scheme == "https" and bool(parsed.hostname)
        local_http_ok = parsed.scheme == "http" and parsed.hostname in _LOCAL_HOSTS
        if not (https_ok or local_http_ok):  # évite d'envoyer la clé en clair sur le réseau
            problems.append("API_ENGINE_BASE_URL doit être en https (http autorisé seulement pour localhost)")
            base_url = DEFAULT_BASE_URLS[provider]

        model = get("API_ENGINE_MODEL")
        if provider == "gemini":
            model = model.removeprefix("models/")  # forme renvoyée par la doc/liste des modèles Google
            if model and not _GEMINI_MODEL_RE.fullmatch(model):
                problems.append("API_ENGINE_MODEL contient des caractères non autorisés pour Gemini (ex. gemini-3.5-flash-lite)")
                model = ""

        return cls(
            provider=provider,
            api_key=get("API_ENGINE_KEY"),
            model=model,
            base_url=base_url,
            timeout_s=number("API_ENGINE_TIMEOUT_S", 60.0, 1.0, 600.0, float),
            max_retries=number("API_ENGINE_MAX_RETRIES", 2, 0, 5, int),
            requests_per_minute=number("API_ENGINE_RPM", 30, 0, 10_000, int),
            token_cap=number("API_ENGINE_TOKEN_CAP", 1_000_000, 0, 1_000_000_000, int),
            max_output_tokens=number("API_ENGINE_MAX_OUTPUT_TOKENS", 4096, 256, 64_000, int),
            batch_size=number("API_ENGINE_BATCH_SIZE", 10, 1, 25, int),
            max_prompt_chars=number("API_ENGINE_MAX_PROMPT_CHARS", 60_000, 1_000, 2_000_000, int),
            price_in_per_mtok=number("API_ENGINE_PRICE_IN_PER_MTOK", None, 0.0, 100_000.0, float),
            price_out_per_mtok=number("API_ENGINE_PRICE_OUT_PER_MTOK", None, 0.0, 100_000.0, float),
            problems=tuple(problems),
        )
