import pytest

from app.ai import registry
from app.ai.base import EngineStatus
from app.contracts.generation import EngineError


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ("API_ENGINE_KEY", "API_ENGINE_MODEL", "API_ENGINE_PROVIDER", "API_ENGINE_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    registry.reset_registry()
    yield
    registry.reset_registry()


def test_list_engines_without_key_api_unavailable():
    statuses = {s.name: s for s in registry.list_engines()}
    assert set(statuses) == {"api", "custom"}
    assert all(isinstance(s, EngineStatus) for s in statuses.values())
    assert statuses["api"].available is False and "API_ENGINE_KEY" in statuses["api"].reason


def test_api_available_with_key_and_model(monkeypatch):
    monkeypatch.setenv("API_ENGINE_KEY", "k-secret")
    monkeypatch.setenv("API_ENGINE_MODEL", "mon-modele")
    status = {s.name: s for s in registry.list_engines()}["api"]
    assert status.available and status.reason is None and status.model == "mon-modele"
    assert "k-secret" not in status.model_dump_json()


def test_custom_missing_is_reported_unavailable_not_crash():
    custom = {s.name: s for s in registry.list_engines()}["custom"]
    # adaptateur absent (ou non entraîné) : indisponible avec une raison claire
    if not custom.available:
        assert custom.reason
    eng = registry.get_engine("custom")
    if not eng.is_available()[0]:
        with pytest.raises(EngineError):
            eng.generate(None)  # type: ignore[arg-type]


def test_custom_import_failure_is_tolerated(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name.startswith("app.ai.custom_engine"):
            raise ImportError("simulé")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    eng = registry.get_engine("custom")
    ok, reason = eng.is_available()
    assert not ok and "custom" in reason.lower()


def test_unknown_engine():
    with pytest.raises(EngineError) as e:
        registry.get_engine("gpt5")
    assert e.value.code == "unknown_engine"


def test_instances_are_shared():
    assert registry.get_engine("api") is registry.get_engine("api")
