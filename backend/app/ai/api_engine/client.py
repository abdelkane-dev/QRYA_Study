"""Client HTTP indépendant (httpx) avec un adaptateur par fournisseur.

- timeouts, retries limités avec backoff sur erreurs transitoires (429, 5xx, timeout, réseau) ;
- toutes les erreurs sont normalisées en EngineError (not_configured, timeout, quota_exceeded,
  provider_error, invalid_output) ;
- la clé API n'est jamais loguée ni incluse dans un message d'erreur.
"""
from __future__ import annotations

import base64
import logging
import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

import httpx

from app.ai.api_engine.config import ApiEngineConfig
from app.ai.api_engine.quotas import QuotaTracker
from app.contracts.generation import EngineError

logger = logging.getLogger("qrya.api_engine")

MAX_BACKOFF_S = 20.0
BASE_BACKOFF_S = 1.0
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504, 529})


@dataclass
class HttpRequestSpec:
    url: str
    headers: dict[str, str]
    json: dict[str, Any]


@dataclass
class Completion:
    text: str
    prompt_tokens: int | None
    completion_tokens: int | None
    truncated: bool
    latency_ms: int = 0


@dataclass(frozen=True)
class Attachment:
    """Média envoyé en ligne (inline) au fournisseur : image, audio ou vidéo."""

    mime_type: str
    data: bytes


class ProviderAdapter(Protocol):
    """Un fournisseur = une classe qui sait construire la requête et lire la réponse."""

    def build_request(self, config: ApiEngineConfig, system: str, user: str) -> HttpRequestSpec: ...

    def parse_response(self, data: dict) -> Completion: ...

    def error_message(self, data: Any) -> str | None: ...


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class AnthropicAdapter:
    API_VERSION = "2023-06-01"

    def build_request(self, config: ApiEngineConfig, system: str, user: str) -> HttpRequestSpec:
        base = config.base_url.rstrip("/")
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        return HttpRequestSpec(
            url=url,
            headers={
                "x-api-key": config.api_key,
                "anthropic-version": self.API_VERSION,
                "content-type": "application/json",
            },
            json={
                "model": config.model,
                "max_tokens": config.max_output_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
        )

    def parse_response(self, data: dict) -> Completion:
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise EngineError("Réponse du fournisseur inattendue (pas de contenu).", code="provider_error")
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        usage: dict = data["usage"] if isinstance(data.get("usage"), dict) else {}
        return Completion(
            text=text,
            prompt_tokens=_int_or_none(usage.get("input_tokens")),
            completion_tokens=_int_or_none(usage.get("output_tokens")),
            truncated=data.get("stop_reason") == "max_tokens",
        )

    def error_message(self, data: Any) -> str | None:
        err = data.get("error") if isinstance(data, dict) else None
        return err.get("message") if isinstance(err, dict) and isinstance(err.get("message"), str) else None


class OpenAICompatibleAdapter:
    def build_request(self, config: ApiEngineConfig, system: str, user: str) -> HttpRequestSpec:
        return HttpRequestSpec(
            url=f"{config.base_url.rstrip('/')}/chat/completions",
            headers={"authorization": f"Bearer {config.api_key}", "content-type": "application/json"},
            json={
                "model": config.model,
                "max_tokens": config.max_output_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )

    def parse_response(self, data: dict) -> Completion:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise EngineError("Réponse du fournisseur inattendue (pas de choix).", code="provider_error")
        choice = choices[0]
        message: dict = choice["message"] if isinstance(choice.get("message"), dict) else {}
        content = message.get("content")
        usage: dict = data["usage"] if isinstance(data.get("usage"), dict) else {}
        return Completion(
            text=content if isinstance(content, str) else "",
            prompt_tokens=_int_or_none(usage.get("prompt_tokens")),
            completion_tokens=_int_or_none(usage.get("completion_tokens")),
            truncated=choice.get("finish_reason") == "length",
        )

    def error_message(self, data: Any) -> str | None:
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return err["message"]
        return err if isinstance(err, str) else None


class GeminiAdapter:
    """API REST native Gemini : POST {base}/v1beta/models/{model}:generateContent.

    La clé passe UNIQUEMENT dans l'en-tête `x-goog-api-key` (jamais dans l'URL, donc jamais dans
    un journal d'accès ou une trace httpx). Sortie JSON demandée via `responseMimeType`.
    """

    supports_media = True
    BLOCK_FINISH_REASONS = frozenset({"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"})

    def build_request(
        self,
        config: ApiEngineConfig,
        system: str,
        user: str,
        *,
        attachments: tuple[Attachment, ...] = (),
        json_output: bool = True,
        max_output_tokens: int | None = None,
    ) -> HttpRequestSpec:
        # Médias avant le texte : ordre recommandé par la documentation Gemini.
        parts: list[dict[str, Any]] = [
            {"inlineData": {"mimeType": a.mime_type, "data": base64.b64encode(a.data).decode("ascii")}}
            for a in attachments
        ]
        parts.append({"text": user})
        generation_config: dict[str, Any] = {"maxOutputTokens": max_output_tokens or config.max_output_tokens}
        if json_output:
            generation_config["responseMimeType"] = "application/json"
        return HttpRequestSpec(
            url=f"{config.base_url.rstrip('/')}/v1beta/models/{config.model}:generateContent",
            headers={"x-goog-api-key": config.api_key, "content-type": "application/json"},
            json={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": generation_config,
            },
        )

    def parse_response(self, data: dict) -> Completion:
        feedback = data.get("promptFeedback")
        block = feedback.get("blockReason") if isinstance(feedback, dict) else None
        if isinstance(block, str) and block:
            raise EngineError(f"Requête refusée par le fournisseur (motif : {block[:60]}).", code="provider_error")
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise EngineError("Réponse du fournisseur inattendue (aucun candidat).", code="provider_error")
        candidate = candidates[0]
        content = candidate.get("content")
        raw_parts = content.get("parts") if isinstance(content, dict) else None
        text = "".join(
            p["text"]
            for p in (raw_parts if isinstance(raw_parts, list) else [])
            if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")
        )
        finish = candidate.get("finishReason")
        if finish in self.BLOCK_FINISH_REASONS and not text:
            raise EngineError(f"Réponse bloquée par le fournisseur (motif : {finish}).", code="provider_error")
        usage: dict = data["usageMetadata"] if isinstance(data.get("usageMetadata"), dict) else {}
        out = [_int_or_none(usage.get("candidatesTokenCount")), _int_or_none(usage.get("thoughtsTokenCount"))]
        known = [v for v in out if v is not None]
        return Completion(
            text=text,
            prompt_tokens=_int_or_none(usage.get("promptTokenCount")),
            # Les tokens de « réflexion » sont facturés comme des tokens de sortie.
            completion_tokens=sum(known) if known else None,
            truncated=finish == "MAX_TOKENS",
        )

    def error_message(self, data: Any) -> str | None:
        err = data.get("error") if isinstance(data, dict) else None
        return err.get("message") if isinstance(err, dict) and isinstance(err.get("message"), str) else None


ADAPTERS: dict[str, ProviderAdapter] = {
    "anthropic": AnthropicAdapter(),
    "openai_compatible": OpenAICompatibleAdapter(),
    "gemini": GeminiAdapter(),
}


def register_adapter(name: str, adapter: ProviderAdapter) -> None:
    """Ajoute un fournisseur (voir README). Pense aussi à l'ajouter dans config.PROVIDERS."""
    ADAPTERS[name] = adapter


class ApiClient:
    def __init__(
        self,
        config: ApiEngineConfig,
        quota: QuotaTracker | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._config = config
        self._quota = quota or QuotaTracker(config.requests_per_minute, config.token_cap)
        self._transport = transport
        self._sleep = sleep

    # -- utilitaires ---------------------------------------------------------------
    def _redact(self, text: str) -> str:
        key = self._config.api_key
        if key:
            text = text.replace(key, "[clé masquée]")
        return text[:300]

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                return min(max(float(retry_after), 0.0), MAX_BACKOFF_S)
            except ValueError:
                pass
        delay = min(BASE_BACKOFF_S * (2**attempt), MAX_BACKOFF_S)
        return delay * (1 + random.random() * 0.25)

    # -- appel principal -----------------------------------------------------------
    def complete(
        self,
        system: str,
        user: str,
        *,
        attachments: tuple[Attachment, ...] = (),
        json_output: bool = True,
        max_output_tokens: int | None = None,
    ) -> Completion:
        """Un appel au fournisseur. `attachments`/`json_output`/`max_output_tokens` : Gemini seulement."""
        config = self._config
        ok, reason = config.check()
        if not ok:
            raise EngineError(reason, code="not_configured")
        adapter = ADAPTERS.get(config.provider)
        if adapter is None:
            raise EngineError(f"Fournisseur non géré : {config.provider}", code="not_configured")

        if attachments or not json_output or max_output_tokens:
            if not getattr(adapter, "supports_media", False):
                raise EngineError(
                    f"Le fournisseur « {config.provider} » ne gère pas l'envoi d'images, d'audio ou de vidéo "
                    "(utiliser API_ENGINE_PROVIDER=gemini).",
                    code="not_configured",
                )
            spec = adapter.build_request(  # type: ignore[call-arg]
                config, system, user, attachments=attachments, json_output=json_output,
                max_output_tokens=max_output_tokens,
            )
        else:
            spec = adapter.build_request(config, system, user)
        last: EngineError | None = None
        started = time.perf_counter()

        with httpx.Client(timeout=httpx.Timeout(config.timeout_s), transport=self._transport) as http:
            for attempt in range(config.max_retries + 1):
                self._quota.before_request()
                retry_after: str | None = None
                try:
                    response = http.post(spec.url, headers=spec.headers, json=spec.json)
                except httpx.TimeoutException:
                    last = EngineError("Le fournisseur n'a pas répondu à temps.", code="timeout", retryable=True)
                except httpx.TransportError as exc:
                    last = EngineError(
                        f"Connexion au fournisseur impossible ({exc.__class__.__name__}).",
                        code="provider_error",
                        retryable=True,
                    )
                else:
                    status = response.status_code
                    if status == 200:
                        completion = self._read_ok(adapter, response)
                        completion.latency_ms = int((time.perf_counter() - started) * 1000)
                        self._quota.record_tokens(completion.prompt_tokens, completion.completion_tokens)
                        return completion
                    last = self._error_for_status(adapter, response)
                    if status not in RETRYABLE_STATUS:
                        raise last
                    retry_after = response.headers.get("retry-after")

                logger.warning(
                    "api_engine transient error provider=%s model=%s attempt=%d code=%s",
                    config.provider, config.model, attempt + 1, last.code,
                )
                if attempt < config.max_retries:
                    self._sleep(self._backoff(attempt, retry_after))

        assert last is not None
        raise last

    # -- lecture des réponses --------------------------------------------------------
    def _read_ok(self, adapter: ProviderAdapter, response: httpx.Response) -> Completion:
        try:
            data = response.json()
        except ValueError:
            raise EngineError("Le fournisseur a renvoyé une réponse non JSON.", code="provider_error") from None
        if not isinstance(data, dict):
            raise EngineError("Réponse du fournisseur inattendue.", code="provider_error")
        return adapter.parse_response(data)

    def _error_for_status(self, adapter: ProviderAdapter, response: httpx.Response) -> EngineError:
        status = response.status_code
        try:
            detail = adapter.error_message(response.json())
        except ValueError:
            detail = None
        suffix = f" : {self._redact(detail)}" if detail else ""
        if status == 429:
            return EngineError(
                f"Quota ou limite de débit du fournisseur atteint (HTTP 429){suffix}", code="quota_exceeded", retryable=True
            )
        if status in (401, 403):
            return EngineError(f"Clé API refusée par le fournisseur (HTTP {status}){suffix}", code="provider_error")
        retryable = status in RETRYABLE_STATUS
        return EngineError(f"Erreur du fournisseur (HTTP {status}){suffix}", code="provider_error", retryable=retryable)
