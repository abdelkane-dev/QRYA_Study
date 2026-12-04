"""Erreurs API simulées avec httpx.MockTransport (ce faux transport n'existe que dans les tests)."""
import json

import httpx
import pytest

from app.ai.api_engine.client import ApiClient
from app.ai.api_engine.config import ApiEngineConfig
from app.contracts.generation import EngineError

from helpers_ai import FAKE_KEY


def anthropic_ok(text="{}", **extra):
    body = {"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 11, "output_tokens": 7}, "stop_reason": "end_turn"}
    body.update(extra)
    return httpx.Response(200, json=body)


def make_client(config, handler, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return ApiClient(config, transport=httpx.MockTransport(handler), sleep=sleeps.append), sleeps


def test_not_configured_makes_no_http_call():
    calls = []
    cfg = ApiEngineConfig.from_env({})
    client, _ = make_client(cfg, lambda r: calls.append(r) or anthropic_ok())
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "not_configured" and calls == []


def test_success_anthropic_request_shape_and_usage(config):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return anthropic_ok('{"items": []}')

    client, _ = make_client(config, handler)
    c = client.complete("SYS", "USER")
    assert c.text == '{"items": []}' and c.prompt_tokens == 11 and c.completion_tokens == 7 and not c.truncated
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["x-api-key"] == FAKE_KEY and "anthropic-version" in seen["headers"]
    assert seen["body"]["system"] == "SYS" and seen["body"]["messages"][0]["content"] == "USER"
    assert seen["body"]["model"] == "test-model"


def test_openai_compatible_adapter():
    cfg = ApiEngineConfig.from_env(
        {"API_ENGINE_PROVIDER": "openai_compatible", "API_ENGINE_KEY": FAKE_KEY, "API_ENGINE_MODEL": "gpt-x", "API_ENGINE_BASE_URL": "https://llm.exemple.org/v1"}
    )
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "length"}], "usage": {"prompt_tokens": 5, "completion_tokens": 3}})

    client, _ = make_client(cfg, handler)
    c = client.complete("S", "U")
    assert seen["url"] == "https://llm.exemple.org/v1/chat/completions" and seen["auth"] == f"Bearer {FAKE_KEY}"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "S"}
    assert c.text == "ok" and c.truncated and c.prompt_tokens == 5


def test_timeout_retries_then_timeout_error(config):
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("lent", request=request)

    client, sleeps = make_client(config, handler)
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "timeout" and e.value.retryable
    assert len(calls) == 3  # 1 essai + 2 retries
    assert len(sleeps) == 2 and sleeps[1] >= sleeps[0]  # backoff croissant


def test_429_then_success_after_retry(config):
    responses = [httpx.Response(429, headers={"retry-after": "3"}, json={"error": {"message": "slow down"}}), anthropic_ok("ok")]
    client, sleeps = make_client(config, lambda r: responses.pop(0))
    assert client.complete("s", "u").text == "ok"
    assert sleeps == [3.0]


def test_429_persistent_is_quota_exceeded(config):
    client, _ = make_client(config, lambda r: httpx.Response(429, json={"error": {"message": "rate limit"}}))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "quota_exceeded" and "rate limit" in str(e.value)


def test_500_retried_then_provider_error(config):
    calls = []

    def handler(r):
        calls.append(1)
        return httpx.Response(500, text="boom")

    client, _ = make_client(config, handler)
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error" and len(calls) == 3


def test_401_not_retried_and_key_never_leaked(config):
    calls = []

    def handler(r):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": f"invalid key {FAKE_KEY}"}})

    client, sleeps = make_client(config, handler)
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error" and len(calls) == 1 and sleeps == []
    assert FAKE_KEY not in str(e.value) and "masquée" in str(e.value)


def test_non_json_200_is_provider_error(config):
    client, _ = make_client(config, lambda r: httpx.Response(200, text="<html>oops</html>"))
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error"


def test_connection_error_is_provider_error(config):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    client, _ = make_client(config, handler)
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "provider_error" and e.value.retryable


def test_local_rpm_quota_blocks_before_http():
    cfg = ApiEngineConfig.from_env({"API_ENGINE_KEY": "k", "API_ENGINE_MODEL": "m", "API_ENGINE_RPM": "1"})
    calls = []
    client, _ = make_client(cfg, lambda r: calls.append(1) or anthropic_ok())
    client.complete("s", "u")
    with pytest.raises(EngineError) as e:
        client.complete("s", "u")
    assert e.value.code == "quota_exceeded" and len(calls) == 1
