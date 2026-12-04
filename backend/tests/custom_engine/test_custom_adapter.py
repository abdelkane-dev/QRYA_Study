"""Tests de l'adaptateur du moteur custom (point d'accueil du modèle perso).

Aucun vrai modèle n'est requis : un plugin de test minimal (pur Python, défini dans un dossier
temporaire) vérifie le chemin de branchement. Il ne sert qu'aux tests, jamais en production.
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ai.custom_engine.adapter import CustomEngine, ManifestError, load_manifest  # noqa: E402
from app.contracts.generation import (  # noqa: E402
    ContextChunk,
    EngineError,
    GenerationRequest,
    GenerationResult,
    ItemType,
)

TEXT = ("La variance est la moyenne des carrés des écarts à la moyenne. L'écart-type est la racine "
        "carrée de la variance. Une série homogène possède un petit écart-type.")

PLUGIN_OK = '''
class P:
    def generate_item(self, task, context, seed=0):
        return {"type": "flashcard", "front": "Terme %d" % seed, "back": context[:40], "explanation": "test"}
def load(model_dir, manifest):
    return P()
'''
PLUGIN_BAD = '''
class P:
    def generate_item(self, task, context, seed=0):
        return {"type": "mcq", "question": "Q ?", "options": ["a"], "correct_answer": "z", "explanation": ""}
def load(model_dir, manifest):
    return P()
'''


def _request(item_type=ItemType.flashcard, count=2) -> GenerationRequest:
    return GenerationRequest(item_type=item_type, count=count,
                             chunks=[ContextChunk(chunk_id="c1", document_id="d1", page=3, text=TEXT)])


def _manifest(**over) -> dict:
    m = {"name": "test-model", "version": "0.1.0", "format": "test-v1", "weights": "w.bin",
         "tokenizer": "tok.json", "entrypoint": "fake_plugin:load", "item_types": ["flashcard", "mcq"],
         "language": "fr", "requires": []}
    m.update(over)
    return m


def _deposit(tmp_path: Path, manifest: dict | str | None, plugin_src: str = PLUGIN_OK, module="fake_plugin") -> Path:
    ml = tmp_path / "ml"
    model = ml / "checkpoints" / "m1"
    model.mkdir(parents=True)
    (model / "w.bin").write_bytes(b"\x00")
    (model / "tok.json").write_text("{}", encoding="utf-8")
    (ml / f"{module}.py").write_text(textwrap.dedent(plugin_src), encoding="utf-8")
    if manifest is not None:
        txt = manifest if isinstance(manifest, str) else json.dumps(manifest)
        (model / "manifest.json").write_text(txt, encoding="utf-8")
    return ml


@pytest.fixture(autouse=True)
def _clean_modules():
    saved_path = list(sys.path)  # chaque test a son propre ml/ : on retire celui du test précédent
    yield
    sys.path[:] = saved_path
    for name in ("fake_plugin", "fake_plugin_bad"):
        sys.modules.pop(name, None)


def test_import_does_not_load_torch():
    code = ("import sys; sys.path.insert(0, r'%s'); import app.ai.custom_engine.adapter as a; "
            "a.CustomEngine().is_available(); print('torch' in sys.modules)") % BACKEND
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False"


def test_no_model_deposited_is_unavailable(tmp_path):
    (tmp_path / "ml" / "checkpoints").mkdir(parents=True)
    eng = CustomEngine(ml_dir=tmp_path / "ml")
    ok, reason = eng.is_available()
    assert ok is False
    assert "non entraîné" in reason and "PLUGIN_GUIDE" in reason
    assert eng.model == ""
    with pytest.raises(EngineError) as exc:
        eng.generate(_request())
    assert exc.value.code == "not_configured"


def test_real_repo_without_deposit_is_unavailable_with_reason():
    ok, reason = CustomEngine().is_available()
    if not ok:  # tant qu'aucun modèle n'est déposé dans le dépôt
        assert reason


@pytest.mark.parametrize("manifest, expected", [
    ("{pas du json", "JSON invalide"),
    (_manifest(name=None), "name"),
    ({k: v for k, v in _manifest().items() if k != "version"}, "version"),
    (_manifest(item_types=[]), "item_types"),
    (_manifest(item_types=["poeme"]), "item_types"),
    (_manifest(tokenizer="../secret.json"), "tokenizer"),
    (_manifest(weights="absent.bin"), "introuvable"),
    (_manifest(entrypoint="os.system"), "entrypoint"),
])
def test_invalid_manifest_gives_clear_error(tmp_path, manifest, expected):
    ml = _deposit(tmp_path, manifest)
    with pytest.raises(ManifestError) as exc:
        load_manifest(ml / "checkpoints" / "m1")
    assert expected in str(exc.value)
    ok, reason = CustomEngine(ml_dir=ml).is_available()
    assert ok is False and expected in reason


def test_entrypoint_outside_ml_dir_rejected(tmp_path):
    ml = _deposit(tmp_path, _manifest(entrypoint="json:loads"))  # module de la stdlib, hors ml/
    ok, reason = CustomEngine(ml_dir=ml).is_available()
    assert ok is False and "entrypoint" in reason


def test_missing_dependency_reported(tmp_path):
    ml = _deposit(tmp_path, _manifest(requires=["paquet_qui_n_existe_pas_123"]))
    ok, reason = CustomEngine(ml_dir=ml).is_available()
    assert ok is False and "paquet_qui_n_existe_pas_123" in reason


def test_valid_plugin_generates_contract_items(tmp_path):
    eng = CustomEngine(ml_dir=_deposit(tmp_path, _manifest()))
    assert eng.is_available() == (True, "")
    assert eng.model == "test-model@0.1.0"
    res = eng.generate(_request(count=2))
    assert isinstance(res, GenerationResult)
    assert res.engine == "custom" and res.model == "test-model@0.1.0"
    assert len(res.items) == 2 and all(it.type == "flashcard" for it in res.items)
    assert res.items[0].source.chunk_id == "c1" and res.items[0].source.quote
    assert any("qualité limitée" in w for w in res.warnings)


def test_unsupported_item_type(tmp_path):
    eng = CustomEngine(ml_dir=_deposit(tmp_path, _manifest()))
    with pytest.raises(EngineError) as exc:
        eng.generate(_request(item_type=ItemType.summary))
    assert exc.value.code == "unsupported_item_type"


def test_invalid_plugin_output_raises_invalid_output(tmp_path):
    ml = _deposit(tmp_path, _manifest(entrypoint="fake_plugin_bad:load"), PLUGIN_BAD, module="fake_plugin_bad")
    with pytest.raises(EngineError) as exc:
        CustomEngine(ml_dir=ml).generate(_request(item_type=ItemType.mcq))
    assert exc.value.code == "invalid_output"



# --------------------------------------------------------------------------- intégrité (audit M4)

import app.ai.custom_engine.adapter as adapter_mod  # noqa: E402


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv(adapter_mod.HASH_ENV, raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("QRYA_CUSTOM_MODEL_DIR", raising=False)
    return monkeypatch


def _hashes(ml: Path) -> str:
    eng = CustomEngine(ml_dir=ml)
    model_dir, manifest = eng._resolve()
    return ",".join(adapter_mod._sha256(p) for _, p in adapter_mod.plugin_files(ml.resolve(), model_dir, manifest))


def test_dev_without_allowlist_is_allowed(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    assert CustomEngine(ml_dir=ml).is_available() == (True, "")


def test_allowlist_matching_allows_generation(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    clean_env.setenv(adapter_mod.HASH_ENV, _hashes(ml))
    eng = CustomEngine(ml_dir=ml)
    assert eng.is_available() == (True, "")
    assert len(eng.generate(_request(count=1)).items) == 1


def test_allowlist_rejects_modified_plugin_without_disk_path(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    clean_env.setenv(adapter_mod.HASH_ENV, _hashes(ml))
    (ml / "fake_plugin.py").write_text(textwrap.dedent(PLUGIN_OK) + "\nimport os  # modifié\n", encoding="utf-8")
    eng = CustomEngine(ml_dir=ml)
    ok, reason = eng.is_available()
    assert ok is False and "fake_plugin.py" in reason and adapter_mod.HASH_ENV in reason
    assert str(tmp_path) not in reason
    with pytest.raises(EngineError):
        eng.generate(_request())
    assert "fake_plugin" not in sys.modules  # le code modifié n'a jamais été importé


def test_allowlist_rejects_changed_weights(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    clean_env.setenv(adapter_mod.HASH_ENV, _hashes(ml))
    (ml / "checkpoints" / "m1" / "w.bin").write_bytes(b"\x01\x02")
    ok, reason = CustomEngine(ml_dir=ml).is_available()
    assert ok is False and "w.bin" in reason


def test_invalid_allowlist_value(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    clean_env.setenv(adapter_mod.HASH_ENV, "pas-un-hash")
    ok, reason = CustomEngine(ml_dir=ml).is_available()
    assert ok is False and "invalide" in reason


def test_production_requires_allowlist(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    clean_env.setenv("APP_ENV", "production")
    ok, reason = CustomEngine(ml_dir=ml).is_available()
    assert ok is False and adapter_mod.HASH_ENV in reason and "production" in reason
    clean_env.setenv(adapter_mod.HASH_ENV, _hashes(ml))
    assert CustomEngine(ml_dir=ml).is_available() == (True, "")


def test_ml_dir_appended_not_inserted(tmp_path, clean_env):
    ml = _deposit(tmp_path, _manifest())
    before = list(sys.path)
    try:
        CustomEngine(ml_dir=ml).generate(_request(count=1))
        assert sys.path[: len(before)] == before and sys.path[-1] == str(ml.resolve())
    finally:
        sys.path[:] = before


def test_loader_error_message_has_no_disk_path(tmp_path, clean_env):
    src = "def load(model_dir, manifest):\n    open(str(model_dir) + '/absent.bin')\n"
    ml = _deposit(tmp_path, _manifest())
    (ml / "fake_plugin.py").write_text(src, encoding="utf-8")
    with pytest.raises(EngineError) as exc:
        CustomEngine(ml_dir=ml).generate(_request())
    assert exc.value.code == "engine_error" and "FileNotFoundError" in str(exc.value)
    assert str(tmp_path) not in str(exc.value) and "absent.bin" not in str(exc.value)


def test_hashes_cli_prints_env_line(tmp_path, clean_env, capsys):
    ml = _deposit(tmp_path, _manifest())
    clean_env.setenv("QRYA_ML_DIR", str(ml))
    assert adapter_mod._main(["hashes", str(ml / "checkpoints" / "m1")]) == 0
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith(adapter_mod.HASH_ENV + "=")][0]
    clean_env.setenv(adapter_mod.HASH_ENV, line.split("=", 1)[1])
    assert CustomEngine(ml_dir=ml).is_available() == (True, "")
