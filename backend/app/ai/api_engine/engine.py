"""ApiEngine : moteur de génération par API externe (implémente GenerationEngine, name="api")."""
from __future__ import annotations

import logging
import math

from app.ai.api_engine.client import ApiClient, Completion
from app.ai.api_engine.config import ApiEngineConfig
from app.ai.api_engine.parsing import estimate_cost, parse_items
from app.ai.api_engine.prompts import build_prompt, prompt_size_chars
from app.ai.api_engine.quotas import QuotaTracker
from app.ai.validation import key_text, validate_result
from app.contracts.generation import (
    ContextChunk,
    EngineError,
    GenerationRequest,
    GenerationResult,
    Item,
    UsageInfo,
)

logger = logging.getLogger("qrya.api_engine")

INVALID_OUTPUT_ATTEMPTS = 2  # 1 essai + 1 relance si la sortie n'est pas du JSON exploitable


def split_batches(count: int, batch_size: int) -> list[int]:
    """Répartit `count` en lots de taille homogène <= batch_size."""
    n = math.ceil(count / batch_size)
    base, extra = divmod(count, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def select_chunks(chunks: list[ContextChunk], max_chars: int) -> tuple[list[ContextChunk], int]:
    """Garde les premiers extraits tant que le budget de caractères tient. Renvoie (retenus, omis)."""
    kept: list[ContextChunk] = []
    for c in chunks:
        if kept and prompt_size_chars(kept + [c]) > max_chars:
            break
        kept.append(c)
    return kept, len(chunks) - len(kept)


class ApiEngine:
    name = "api"

    def __init__(self, config: ApiEngineConfig | None = None, client: ApiClient | None = None):
        self.config = config or ApiEngineConfig.from_env()
        self._client = client or ApiClient(self.config, QuotaTracker(self.config.requests_per_minute, self.config.token_cap))

    @property
    def model(self) -> str:
        return self.config.model

    def is_available(self) -> tuple[bool, str]:
        return self.config.check()

    def generate(self, request: GenerationRequest) -> GenerationResult:
        ok, reason = self.is_available()
        if not ok:
            raise EngineError(reason, code="not_configured")

        chunks, omitted = select_chunks(request.chunks, self.config.max_prompt_chars)
        effective = request.model_copy(update={"chunks": chunks})
        warnings: list[str] = []
        if omitted:
            warnings.append(f"{omitted} extrait(s) non envoyé(s) au modèle (budget de contexte atteint).")

        items: list[Item] = []
        title = request.title
        prompt_tokens = completion_tokens = 0
        tokens_known = True
        latency_ms = 0

        for batch_no, n in enumerate(split_batches(request.count, self.config.batch_size), start=1):
            try:
                batch_title, batch_items, batch_warn, completion = self._run_batch(
                    effective, n, [key_text(i) for i in items]
                )
            except EngineError as exc:
                if not items:
                    raise
                warnings.append(f"Lot {batch_no} échoué ({exc.code}) : résultat partiel.")
                logger.warning("api_engine batch %d failed code=%s", batch_no, exc.code)
                break
            if batch_no == 1:
                title = batch_title
            items.extend(batch_items)
            warnings.extend(batch_warn)
            latency_ms += completion.latency_ms
            if completion.prompt_tokens is None or completion.completion_tokens is None:
                tokens_known = False
            prompt_tokens += completion.prompt_tokens or 0
            completion_tokens += completion.completion_tokens or 0

        usage = UsageInfo(
            prompt_tokens=prompt_tokens if tokens_known else None,
            completion_tokens=completion_tokens if tokens_known else None,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(
                prompt_tokens if tokens_known else None,
                completion_tokens if tokens_known else None,
                self.config.price_in_per_mtok,
                self.config.price_out_per_mtok,
            ),
        )
        result = GenerationResult(
            title=title, items=items, engine="api", model=self.config.model, usage=usage, warnings=warnings
        )
        return validate_result(result, effective)

    def _run_batch(
        self, request: GenerationRequest, n: int, already: list[str]
    ) -> tuple[str, list[Item], list[str], Completion]:
        last_error: EngineError | None = None
        for _ in range(INVALID_OUTPUT_ATTEMPTS):
            prompt = build_prompt(request, n, already_generated=already or None)
            completion = self._client.complete(prompt.system, prompt.user)
            try:
                if completion.truncated:
                    raise EngineError(
                        "Réponse du modèle tronquée : réduisez API_ENGINE_BATCH_SIZE ou augmentez API_ENGINE_MAX_OUTPUT_TOKENS.",
                        code="invalid_output",
                    )
                title, batch_items, warns = parse_items(completion.text, request)
                return title, batch_items, warns, completion
            except EngineError as exc:
                last_error = exc
                logger.warning("api_engine invalid output: %s", exc)
        assert last_error is not None
        raise last_error
