"""Quotas locaux : requêtes par minute (fenêtre glissante) et plafond cumulé de tokens."""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable

from app.contracts.generation import EngineError


class QuotaTracker:
    def __init__(self, requests_per_minute: int, token_cap: int, clock: Callable[[], float] = time.monotonic):
        self._rpm = requests_per_minute
        self._cap = token_cap
        self._clock = clock
        self._stamps: deque[float] = deque()
        self._tokens_used = 0
        self._lock = threading.Lock()

    @property
    def tokens_used(self) -> int:
        return self._tokens_used

    def before_request(self) -> None:
        """Réserve une requête ou lève EngineError(quota_exceeded)."""
        with self._lock:
            if self._cap and self._tokens_used >= self._cap:
                raise EngineError(
                    "Plafond de tokens du moteur API atteint (API_ENGINE_TOKEN_CAP).",
                    code="quota_exceeded",
                )
            if self._rpm:
                now = self._clock()
                while self._stamps and now - self._stamps[0] >= 60.0:
                    self._stamps.popleft()
                if len(self._stamps) >= self._rpm:
                    raise EngineError(
                        "Trop de requêtes vers le moteur API (limite par minute atteinte). Réessayez dans un instant.",
                        code="quota_exceeded",
                        retryable=True,
                    )
                self._stamps.append(now)

    def record_tokens(self, prompt_tokens: int | None, completion_tokens: int | None) -> None:
        with self._lock:
            self._tokens_used += (prompt_tokens or 0) + (completion_tokens or 0)
