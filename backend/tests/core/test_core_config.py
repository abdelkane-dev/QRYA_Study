from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.security import hash_password, verify_password

GOOD_KEY = "Zq8-vT3pLw_9xKc2NfR7mYb4HsJd6GaE1uVo0iXe"  # valeur de TEST (variée, 40 car.), pas un secret
PG_URL = "postgresql+psycopg://qrya:mdp-de-test-solide@127.0.0.1:5432/qrya"


def test_production_refuses_weak_or_missing_secret():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY="")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY="changeme")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY="x" * 40, CORS_ORIGINS="*")
    ok = Settings(_env_file=None, APP_ENV="production", SECRET_KEY=GOOD_KEY, DATABASE_URL=PG_URL)
    assert ok.cors_origins == ["http://localhost:3000"]


def test_dev_without_secret_gets_random_ephemeral_key():
    a = Settings(_env_file=None, APP_ENV="development", SECRET_KEY="")
    b = Settings(_env_file=None, APP_ENV="development", SECRET_KEY="")
    assert len(a.SECRET_KEY.get_secret_value()) >= 32
    assert a.SECRET_KEY.get_secret_value() != b.SECRET_KEY.get_secret_value()


def test_env_file_loaded_into_environ_without_override(tmp_path, monkeypatch):
    import os

    import app.core.config as cfg
    from app import main

    (tmp_path / ".env").write_text("QRYA_TEST_ONLY_VAR=depuis-env\nQRYA_TEST_KEEP=fichier\n", encoding="utf-8")
    monkeypatch.setattr(cfg, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(cfg, "BACKEND_DIR", tmp_path / "absent")
    monkeypatch.delenv("QRYA_TEST_ONLY_VAR", raising=False)
    monkeypatch.setenv("QRYA_TEST_KEEP", "process")
    main._load_env_files()
    try:
        assert os.environ["QRYA_TEST_ONLY_VAR"] == "depuis-env"
        assert os.environ["QRYA_TEST_KEEP"] == "process"  # l'environnement réel reste prioritaire
    finally:
        os.environ.pop("QRYA_TEST_ONLY_VAR", None)


def test_password_hashing_argon2():
    h = hash_password("motdepasse-solide")
    assert h.startswith("$argon2id$") and "motdepasse" not in h
    assert verify_password("motdepasse-solide", h)
    assert not verify_password("autre", h)
    assert not verify_password("x", None)
    assert not verify_password("x", "pas-un-hash")
