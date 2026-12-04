"""Limitation de débit, verrouillage progressif de la connexion et générations simultanées.

Choix : compteurs en mémoire du processus, derrière l'interface `RateLimitStore`.
- Simple, sans nouvelle infrastructure, testable (horloge injectable).
- Limite connue : avec plusieurs workers uvicorn, chaque processus a ses propres compteurs
  (limite effective = limite x nombre de workers). Pour un déploiement multi-processus,
  écrire une implémentation partagée (Redis, table SQL) de `RateLimitStore`.
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator, Protocol

from fastapi import Request

from app.core.errors import ConflictError, RateLimitedError

_MAX_KEYS = 100_000  # borne mémoire : au-delà, les clés les plus anciennes sont oubliées


@dataclass(frozen=True)
class Rule:
    limit: int      # nombre de requêtes autorisées (0 = règle désactivée)
    window_s: int   # fenêtre glissante en secondes

    @classmethod
    def parse(cls, spec: str) -> "Rule":
        limit, window = spec.strip().split("/")
        return cls(int(limit), int(window))


class RateLimitStore(Protocol):
    def hit_if_below(self, key: str, limit: int, window_s: float) -> float:
        """Enregistre un passage si moins de `limit` dans la fenêtre ; renvoie 0 ou l'attente (s)."""

    def add(self, key: str, window_s: float) -> None: ...

    def stats(self, key: str, window_s: float) -> tuple[int, float | None]:
        """(nombre de passages dans la fenêtre, horodatage du dernier)."""

    def reset(self, key: str) -> None: ...

    def now(self) -> float: ...


class MemoryRateLimitStore:
    """Fenêtres glissantes en mémoire (thread-safe)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = _MAX_KEYS):
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def now(self) -> float:
        return self._clock()

    def _window(self, key: str, window_s: float, now: float) -> deque[float]:
        dq = self._hits.get(key)
        if dq is None:
            if len(self._hits) >= self._max_keys:
                self._evict(now, window_s)
            dq = self._hits[key] = deque()
        while dq and now - dq[0] >= window_s:
            dq.popleft()
        return dq

    def _evict(self, now: float, window_s: float) -> None:
        for k in [k for k, dq in self._hits.items() if not dq or now - dq[-1] >= window_s]:
            del self._hits[k]
        while len(self._hits) >= self._max_keys:  # toujours plein : oublie les plus anciennes
            del self._hits[next(iter(self._hits))]

    def hit_if_below(self, key: str, limit: int, window_s: float) -> float:
        with self._lock:
            now = self._clock()
            dq = self._window(key, window_s, now)
            if len(dq) >= limit:
                return max(0.001, dq[0] + window_s - now)
            dq.append(now)
            return 0.0

    def add(self, key: str, window_s: float) -> None:
        with self._lock:
            now = self._clock()
            self._window(key, window_s, now).append(now)

    def stats(self, key: str, window_s: float) -> tuple[int, float | None]:
        with self._lock:
            dq = self._window(key, window_s, self._clock())
            return len(dq), (dq[-1] if dq else None)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


class RateLimiter:
    def __init__(self, store: RateLimitStore, enabled: bool = True):
        self.store = store
        self.enabled = enabled

    def check(self, scope: str, key: str, rule: Rule, message: str) -> None:
        """Compte une requête ; lève RateLimitedError (429 + Retry-After) si la règle est dépassée."""
        if not self.enabled or rule.limit <= 0:
            return
        wait = self.store.hit_if_below(f"{scope}:{key}", rule.limit, rule.window_s)
        if wait > 0:
            raise RateLimitedError(f"{message} Réessayez dans {_human(wait)}.", retry_after=wait)


def _email_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]


def _human(seconds: float) -> str:
    s = max(1, int(seconds + 0.999))
    if s < 120:
        return f"{s} s"
    return f"{(s + 59) // 60} min"


class LoginGuard:
    """Verrouillage progressif : après N échecs dans la fenêtre, attente base x 2^(échecs-N), plafonnée.

    Deux compteurs indépendants : par email (même pour un compte inexistant : pas d'énumération)
    et par IP. Pendant un verrouillage, le mot de passe n'est pas vérifié (aucun coût argon2).
    """

    def __init__(self, store: RateLimitStore, *, window_s: int, max_per_email: int, max_per_ip: int,
                 base_lock_s: int, max_lock_s: int, enabled: bool = True):
        self.store = store
        self.window_s = window_s
        self.max_per_email = max_per_email
        self.max_per_ip = max_per_ip
        self.base_lock_s = base_lock_s
        self.max_lock_s = max(max_lock_s, base_lock_s)
        self.enabled = enabled

    def _keys(self, ip: str | None, email: str) -> list[tuple[str, int]]:
        keys = [(f"login:email:{_email_key(email)}", self.max_per_email)]
        if ip:
            keys.append((f"login:ip:{ip}", self.max_per_ip))
        return [(k, m) for k, m in keys if m > 0]

    def _wait(self, key: str, max_failures: int) -> float:
        count, last = self.store.stats(key, self.window_s)
        if count < max_failures or last is None:
            return 0.0
        lock = min(self.base_lock_s * (2 ** min(count - max_failures, 20)), self.max_lock_s)
        return max(0.0, last + lock - self.store.now())

    def check(self, ip: str | None, email: str) -> None:
        if not self.enabled:
            return
        wait = max((self._wait(k, m) for k, m in self._keys(ip, email)), default=0.0)
        if wait > 0:
            raise RateLimitedError(
                f"Trop de tentatives de connexion. Réessayez dans {_human(wait)}.",
                retry_after=wait, code="login_locked")

    def record_failure(self, ip: str | None, email: str) -> None:
        if self.enabled:
            for key, _ in self._keys(ip, email):
                self.store.add(key, self.window_s)

    def record_success(self, email: str) -> None:
        # Seul le compteur de l'email est remis à zéro : se connecter à son propre compte
        # ne doit pas effacer les échecs accumulés par une IP.
        self.store.reset(f"login:email:{_email_key(email)}")


def client_ip(request: Request, trusted_proxies: frozenset[str]) -> str | None:
    """IP du client. Derrière un proxy de confiance, lit X-Forwarded-For (dernière IP non fiable).

    Renvoie None si la requête vient d'un proxy de confiance sans X-Forwarded-For (IP réelle inconnue).
    """
    host = request.client.host if request.client else None
    if host and host in trusted_proxies:
        forwarded = request.headers.get("x-forwarded-for", "")
        for part in reversed([p.strip() for p in forwarded.split(",") if p.strip()]):
            if part not in trusted_proxies:
                return part[:64]
        return None
    return host[:64] if host else None


class GenerationGate:
    """Une génération active par utilisateur + plafond global (protège le pool de threads)."""

    def __init__(self, max_concurrent: int):
        self.max_concurrent = max_concurrent
        self._active: set[str] = set()
        self._lock = threading.Lock()

    @property
    def active_count(self) -> int:
        return len(self._active)

    @contextmanager
    def slot(self, user_id: str) -> Iterator[None]:
        with self._lock:
            if user_id in self._active:
                raise ConflictError(
                    "Une génération est déjà en cours pour votre compte. Attendez qu'elle se termine.",
                    code="generation_in_progress")
            if len(self._active) >= self.max_concurrent:
                raise RateLimitedError(
                    "Le serveur traite déjà le nombre maximal de générations. Réessayez dans un instant.",
                    retry_after=15, code="server_busy")
            self._active.add(user_id)
        try:
            yield
        finally:
            with self._lock:
                self._active.discard(user_id)
