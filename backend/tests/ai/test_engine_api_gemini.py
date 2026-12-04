"""Fournisseur « gemini » : requêtes REST bien formées, lecture des réponses, erreurs normalisées.

Faux transport httpx.MockTransport UNIQUEMENT : aucun appel réseau réel n'est fait ici, donc le vrai
service Google n'est pas testé par cette suite.
"""
import json

import httpx
import pytest

from app.ai.api_engine.client import ApiClient, Attachment
from app.ai.api_engine.config import ApiEngineConfig
from app.ai.api_engine.engine import ApiEngine
from app.contracts.generation import EngineError

from helpers_ai import FAKE_KEY, mcq_json


def gemini_config(**extra) -> ApiEngineConfig:
    env = {
        "API_ENGINE_PROVIDER": "gemini",
        "API_ENGINE_KEY": FAKE_KEY,
        "API_ENGINE_MODEL": "gemini-test-model",
        "API_ENGINE_RPM": "0",
        "API_ENGINE_MAX_RETRIES": "2",
    }
    env.update(extra)
    return ApiEngineConfig.from_env(env)


def gemini_ok(text="{}", finish="STOP", usage=None, **extra):
    body = {
        "candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": finish}],
        "usageMetadata": usage or {"promptTokenCount": 12, "candidatesTokenCount": 7, "totalTokenCount": 19},
    }
    body.update(extra)
    return httpx.Response(200, json=body)


def make_client(config, handler, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return ApiClient(config, transport=httpx.MockTransport(handler), sleep=sleeps.append), sleeps


def test_request_is_well_formed_and_key_only_in_header():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return gemini_ok('{"items": []}')

    client, _ = make_client(gemini_config(), handler)
    c = client.complete("SYS", "USER")
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test-model:generateContent"
    assert seen["headers"]["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in seen["url"] and "key=" not in seen["url"]
    assert "authorization" not in seen["headers"]
    body = seen["body"]
    assert body["systemInstruction"] == {"parts": [{"text": "SYS"}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "USER"}]}]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["maxOutputTokens"] == 4096
    assert c.text == '{"items": []}' and c.prompt_tokens == 12 and c.completion_tokens == 7 and not c.truncated


def test_attachments_are_sent_inline_base64_before_the_text():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return gemini_ok("{}")

    client, _ = make_client(gemini_config(), handler)
    client.complete("S", "U", attachments=(Attachment("audio/mpeg", b"\x00\x01abc"),), max_output_tokens=999)
    parts = seen["body"]["contents"][0]["parts"]
    assert parts[0] == {"inlineData": {"mimeType": "audio/mpeg", "data": "AAFhYmM="}}
    assert parts[1] == {"text": "U"}
    assert seen["body"]["generationConfig"]["maxOutputTokens"] == 999


def test_usage_includes_thinking_tokens_and_truncation_flag():
    usage = {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 40}
    client, _ = make_client(gemini_config(), lambda r: gemini_ok("{", finish="MAX_TOKENS", usage=usage))
    c = client.complete("s", "u")
    assert c.prompt_tokens == 10 and c.completion_tokens == 45 and c.truncated


def test_thought_parts_are_not_part_of_the_answer():
    body = {"candidates": [{"content": {"parts": [{"text": "réflexion interne", "thought": True}, {"text": '{"a": 1}'}]},
                            "finishReason": "STOP"}]}
    client, _ = make_client(gemini_config(), lambda r: httpx.Response(200, json=body))
    c = client.complete("s", "u")
    assert c.text == '{"a": 1}' and c.prompt_tokens is None and c.completion_tokens is None


def test_blocked_prompt_and_blocked_answer_are_provider_errors():
    client, _ = make_client(gemini_config(), lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error" and "SAFETY" in str(e.value)

    blocked = {"candidates": [{"finishReason": "SAFETY"}]}
    client, _ = make_client(gemini_config(), lambda r: httpx.Response(200, json=blocked))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error"


def test_no_candidates_is_provider_error():
    client, _ = make_client(gemini_config(), lambda r: httpx.Response(200, json={"candidates": []}))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error"


def test_429_is_retried_with_backoff_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, json={"error": {"code": 429, "message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}},
                                  headers={"retry-after": "2"})
        return gemini_ok("{}")

    client, sleeps = make_client(gemini_config(), handler)
    assert client.complete("s", "u").text == "{}"
    assert len(calls) == 3 and sleeps == [2.0, 2.0]


def test_429_exhausted_is_quota_exceeded():
    client, sleeps = make_client(gemini_config(), lambda r: httpx.Response(429, json={"error": {"message": "quota"}}))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "quota_exceeded" and e.value.retryable and len(sleeps) == 2


def test_500_retried_then_provider_error():
    calls = []
    client, _ = make_client(gemini_config(), lambda r: calls.append(1) or httpx.Response(500, json={"error": {"message": "boom"}}))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error" and len(calls) == 3


def test_timeout_is_normalized_and_retried():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("lent", request=request)

    client, _ = make_client(gemini_config(), handler)
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "timeout" and e.value.retryable and len(calls) == 3


def test_rejected_key_is_not_retried_and_never_echoed():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"error": {"code": 400, "message": f"API key not valid: {FAKE_KEY}", "status": "INVALID_ARGUMENT"}})

    client, _ = make_client(gemini_config(), handler)
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert len(calls) == 1 and FAKE_KEY not in str(e.value) and "clé masquée" in str(e.value)


def test_not_configured_makes_no_call():
    calls = []
    cfg = ApiEngineConfig.from_env({"API_ENGINE_PROVIDER": "gemini"})
    client, _ = make_client(cfg, lambda r: calls.append(1) or gemini_ok())
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "not_configured" and calls == []


def test_attachments_refused_for_providers_without_media_support():
    cfg = ApiEngineConfig.from_env({"API_ENGINE_PROVIDER": "anthropic", "API_ENGINE_KEY": FAKE_KEY, "API_ENGINE_MODEL": "m"})
    calls = []
    client, _ = make_client(cfg, lambda r: calls.append(1))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u", attachments=(Attachment("image/png", b"x"),))
    assert e.value.code == "not_configured" and calls == []


@pytest.mark.parametrize("model", ["../evil", "gemini x", "a/b", "m?key=1", "m:generateContent", "é"])
def test_model_name_cannot_alter_the_url_path(model):
    cfg = gemini_config(API_ENGINE_MODEL=model)
    ok, reason = cfg.check()
    assert not ok and "API_ENGINE_MODEL" in reason


def test_models_prefix_is_accepted_and_removed():
    assert gemini_config(API_ENGINE_MODEL="models/gemini-test-model").model == "gemini-test-model"


def test_default_base_url_and_http_rejected():
    assert gemini_config().base_url == "https://generativelanguage.googleapis.com"
    cfg = gemini_config(API_ENGINE_BASE_URL="http://exemple.org")
    assert not cfg.check()[0]


def test_api_engine_generates_items_through_gemini(make_request):
    cfg = gemini_config()
    seen = {}

    def handler(request):
        seen["key"] = request.headers["x-goog-api-key"]
        seen["system"] = json.loads(request.content)["systemInstruction"]["parts"][0]["text"]
        return gemini_ok(mcq_json(2), usage={"promptTokenCount": 100, "candidatesTokenCount": 50})

    client = ApiClient(cfg, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    engine = ApiEngine(cfg, client)
    res = engine.generate(make_request(count=2))
    assert res.engine == "api" and res.model == "gemini-test-model" and len(res.items) == 2
    assert seen["key"] == FAKE_KEY and seen["system"]
    assert res.usage.prompt_tokens == 100 and res.usage.completion_tokens == 50
