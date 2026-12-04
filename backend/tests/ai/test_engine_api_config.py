from app.ai.api_engine.config import ApiEngineConfig
from app.ai.api_engine.quotas import QuotaTracker
from app.contracts.generation import EngineError

import pytest


def test_defaults_without_key_not_configured():
    cfg = ApiEngineConfig.from_env({})
    ok, reason = cfg.check()
    assert not ok and "API_ENGINE_KEY" in reason
    assert cfg.provider == "anthropic" and cfg.max_retries == 2


def test_model_required():
    ok, reason = ApiEngineConfig.from_env({"API_ENGINE_KEY": "k"}).check()
    assert not ok and "API_ENGINE_MODEL" in reason


def test_configured_and_summary_hides_key():
    cfg = ApiEngineConfig.from_env({"API_ENGINE_KEY": "SECRET-XYZ", "API_ENGINE_MODEL": "m"})
    assert cfg.check() == (True, "")
    assert "SECRET-XYZ" not in repr(cfg)
    assert "SECRET-XYZ" not in str(cfg.public_summary())
    assert cfg.public_summary()["key_configured"] is True


def test_invalid_values_reported_not_crashing():
    cfg = ApiEngineConfig.from_env(
        {
            "API_ENGINE_KEY": "k",
            "API_ENGINE_MODEL": "m",
            "API_ENGINE_PROVIDER": "bidon",
            "API_ENGINE_TIMEOUT_S": "abc",
            "API_ENGINE_MAX_RETRIES": "99",
        }
    )
    ok, reason = cfg.check()
    assert not ok
    assert "API_ENGINE_PROVIDER" in reason and "API_ENGINE_TIMEOUT_S" in reason and "API_ENGINE_MAX_RETRIES" in reason


def test_http_base_url_refused_except_localhost():
    bad = ApiEngineConfig.from_env(
        {"API_ENGINE_KEY": "k", "API_ENGINE_MODEL": "m", "API_ENGINE_BASE_URL": "http://exemple.com/v1"}
    )
    assert not bad.check()[0]
    local = ApiEngineConfig.from_env(
        {
            "API_ENGINE_PROVIDER": "openai_compatible",
            "API_ENGINE_KEY": "k",
            "API_ENGINE_MODEL": "m",
            "API_ENGINE_BASE_URL": "http://localhost:11434/v1/",
        }
    )
    assert local.check()[0] and local.base_url == "http://localhost:11434/v1"


def test_rpm_quota_sliding_window():
    now = [0.0]
    q = QuotaTracker(2, 0, clock=lambda: now[0])
    q.before_request()
    q.before_request()
    with pytest.raises(EngineError) as e:
        q.before_request()
    assert e.value.code == "quota_exceeded"
    now[0] = 61.0
    q.before_request()  # la fenêtre a glissé


def test_token_cap():
    q = QuotaTracker(0, 100)
    q.before_request()
    q.record_tokens(60, 50)
    with pytest.raises(EngineError) as e:
        q.before_request()
    assert e.value.code == "quota_exceeded"
