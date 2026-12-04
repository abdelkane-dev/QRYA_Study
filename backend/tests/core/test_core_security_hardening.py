"""Correctifs de l'audit de sécurité (docs/SECURITY_AUDIT.md) : débit, verrouillage, quotas,
générations simultanées, limites d'archives, sous-processus d'extraction, config production,
inscription, messages d'erreur sans chemin, PATCH /me, export Anki."""
from __future__ import annotations

import io
import os
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.requests import Request

from app.contracts.generation import EngineError, UsageInfo
from app.core.config import Settings
from app.core.errors import ConflictError, RateLimitedError
from app.core.rate_limit import GenerationGate, LoginGuard, MemoryRateLimitStore, Rule, client_ip
from app.core.redact import MASK, redact_paths
from app.core.sandbox import SandboxError, SandboxLimits, run_isolated
from app.main import create_app
from app.services import export_service, integrations, upload_validation
from fakes_core import FakeTestEngine
from helpers_core import API, TXT, assert_error, auth, generate, make_course, ready_document, register, upload

GOOD = "motdepasse-solide"
GOOD_KEY = "Zq8-vT3pLw_9xKc2NfR7mYb4HsJd6GaE1uVo0iXe"  # valeur de TEST, pas un secret
PG_URL = "postgresql+psycopg://qrya:mdp-de-test-solide@127.0.0.1:5432/qrya"


@pytest.fixture
def make_client(tmp_path):
    made = []

    def _make(**over) -> TestClient:
        cfg = dict(_env_file=None, APP_ENV="test",
                   DATABASE_URL=f"sqlite:///{(tmp_path / f'db{len(made)}.db').as_posix()}",
                   SECRET_KEY="k" * 48, STORAGE_DIR=tmp_path / "storage", MAX_UPLOAD_MB=1, MAX_MEDIA_UPLOAD_MB=1, LOG_LEVEL="WARNING")
        cfg.update(over)
        app = create_app(Settings(**cfg), create_tables=True)
        client = TestClient(app)
        client.__enter__()
        made.append((app, client))
        return client

    yield _make
    for app, client in made:
        client.__exit__(None, None, None)
        app.state.engine.dispose()


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _login(client, email, password, headers=None):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password}, headers=headers or {})


# --------------------------------------------------------------------------- H1 : connexion

def test_login_locked_after_5_failures_per_email_even_with_good_password(client):
    register(client)
    for _ in range(5):
        assert_error(_login(client, "alice@example.com", "mauvais-mdp"), 401, "invalid_credentials")
    r = _login(client, "alice@example.com", GOOD)
    body = assert_error(r, 429, "login_locked")
    assert int(r.headers["retry-after"]) >= 1 and "Réessayez" in body["error"]["message"]
    # Un autre compte n'est pas touché (le compteur IP est plus large : 20 par défaut).
    register(client, "bob@example.com")
    assert _login(client, "bob@example.com", GOOD).status_code == 200


def test_unknown_email_is_locked_the_same_way(client):
    for _ in range(5):
        assert_error(_login(client, "inconnu@example.com", "x"), 401, "invalid_credentials")
    assert_error(_login(client, "inconnu@example.com", "x"), 429, "login_locked")


def test_login_ip_counter_locks_across_emails(make_client):
    c = make_client(LOGIN_MAX_FAILURES_PER_IP=3, LOGIN_MAX_FAILURES_PER_EMAIL=50)
    register(c, "alice@example.com")
    for i in range(3):
        assert_error(_login(c, f"cible{i}@example.com", "x"), 401)
    assert_error(_login(c, "alice@example.com", GOOD), 429, "login_locked")


def test_success_resets_email_counter(client):
    register(client)
    for _ in range(4):
        _login(client, "alice@example.com", "mauvais-mdp")
    assert _login(client, "alice@example.com", GOOD).status_code == 200
    for _ in range(4):
        assert_error(_login(client, "alice@example.com", "mauvais-mdp"), 401)
    assert _login(client, "alice@example.com", GOOD).status_code == 200


def test_lockout_is_progressive_and_capped():
    clock = FakeClock()
    store = MemoryRateLimitStore(clock=clock)
    g = LoginGuard(store, window_s=900, max_per_email=5, max_per_ip=0, base_lock_s=60, max_lock_s=200)
    for _ in range(5):
        g.check(None, "a@x.fr")
        g.record_failure(None, "a@x.fr")
    with pytest.raises(RateLimitedError) as e:
        g.check(None, "a@x.fr")
    assert e.value.retry_after == 60
    clock.t += 61
    g.check(None, "a@x.fr")                # déverrouillé
    g.record_failure(None, "a@x.fr")       # 6e échec -> 120 s
    with pytest.raises(RateLimitedError) as e:
        g.check(None, "a@x.fr")
    assert e.value.retry_after == 120
    clock.t += 121
    g.record_failure(None, "a@x.fr")       # 7e échec -> 240 s plafonné à 200
    with pytest.raises(RateLimitedError) as e:
        g.check(None, "a@x.fr")
    assert e.value.retry_after == 200
    clock.t += 901                         # fenêtre écoulée : compteur vide
    g.check(None, "a@x.fr")


def test_rate_limit_disabled_by_config(make_client):
    c = make_client(RATE_LIMIT_ENABLED=False, RATE_LIMIT_REGISTER="1/3600")
    for i in range(7):
        register(c, f"u{i}@example.com")
        assert_error(_login(c, f"u{i}@example.com", "mauvais-mdp"), 401)


def _request(host: str, xff: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "client": (host, 1234), "headers": headers, "method": "GET", "path": "/"})


def test_client_ip_trusts_forwarded_for_only_from_trusted_proxy():
    trusted = frozenset({"127.0.0.1"})
    assert client_ip(_request("203.0.113.9", "1.2.3.4"), trusted) == "203.0.113.9"  # en-tête ignoré
    assert client_ip(_request("127.0.0.1", "6.6.6.6, 198.51.100.7"), trusted) == "198.51.100.7"
    assert client_ip(_request("127.0.0.1"), trusted) is None  # proxy sans en-tête : IP inconnue


def test_memory_store_is_bounded():
    store = MemoryRateLimitStore(max_keys=10)
    for i in range(100):
        store.add(f"k{i}", 60)
    assert len(store._hits) <= 10


# --------------------------------------------------------------------------- H1 : autres routes

def test_register_rate_limited_per_ip(make_client):
    c = make_client(RATE_LIMIT_REGISTER="2/3600")
    register(c, "a@example.com")
    register(c, "b@example.com")
    r = c.post(f"{API}/auth/register", json={"email": "c@example.com", "password": GOOD})
    assert_error(r, 429, "rate_limited")
    assert int(r.headers["retry-after"]) > 0


def test_upload_rate_limited_per_user(make_client, fake_processing):
    c = make_client(RATE_LIMIT_UPLOADS="1/3600")
    alice, bob = auth(c, "alice@example.com"), auth(c, "bob@example.com")
    cid = make_course(c, alice)
    assert upload(c, alice, cid).status_code == 201
    assert_error(upload(c, alice, cid), 429, "rate_limited")
    bob_cid = make_course(c, bob)
    assert upload(c, bob, bob_cid).status_code == 201  # compteur par utilisateur


def test_generation_rate_limited_per_user(make_client, fake_processing, fake_engine):
    c = make_client(RATE_LIMIT_GENERATIONS="1/3600")
    alice = auth(c)
    cid = make_course(c, alice)
    doc = ready_document(c, alice, cid)
    assert generate(c, alice, cid, [doc]).status_code == 201
    assert_error(generate(c, alice, cid, [doc]), 429, "rate_limited")


def test_retry_after_is_exposed_to_browser(client):
    r = client.options(f"{API}/auth/login", headers={"Origin": "http://localhost:3000",
                                                     "Access-Control-Request-Method": "POST"})
    assert r.status_code == 200
    # en-tête lisible par le front sur la vraie réponse
    resp = client.get(f"{API}/health", headers={"Origin": "http://localhost:3000"})
    assert "retry-after" in resp.headers.get("access-control-expose-headers", "").lower()


# --------------------------------------------------------------------------- M3 : une génération active

def test_generation_gate_one_per_user_and_global_cap():
    gate = GenerationGate(max_concurrent=2)
    with gate.slot("u1"):
        with pytest.raises(ConflictError) as e:
            with gate.slot("u1"):
                pass
        assert e.value.code == "generation_in_progress" and e.value.status_code == 409
        with gate.slot("u2"):
            with pytest.raises(RateLimitedError) as e2:
                with gate.slot("u3"):
                    pass
            assert e2.value.code == "server_busy"
    assert gate.active_count == 0  # libéré même après erreur
    with gate.slot("u1"):
        pass


def test_second_generation_while_one_is_active_returns_409(client, alice, fake_processing, fake_engine):
    cid = make_course(client, alice)
    doc = ready_document(client, alice, cid)
    me = client.get(f"{API}/me", headers=alice).json()
    gate = client.app.state.generation_gate
    with gate.slot(me["id"]):  # simule une génération en cours pour Alice
        assert_error(generate(client, alice, cid, [doc]), 409, "generation_in_progress")
    assert generate(client, alice, cid, [doc]).status_code == 201


def test_gate_released_when_engine_fails(client, alice, fake_processing, monkeypatch):
    class Boom(FakeTestEngine):
        def generate(self, request):
            raise EngineError("Délai dépassé (test).", code="timeout")

    monkeypatch.setattr(integrations, "get_engine", lambda name: Boom())
    cid = make_course(client, alice)
    doc = ready_document(client, alice, cid)
    assert_error(generate(client, alice, cid, [doc]), 504, "timeout")
    assert client.app.state.generation_gate.active_count == 0


# --------------------------------------------------------------------------- M1 : quota par utilisateur

class TokenEngine(FakeTestEngine):
    def __init__(self):
        super().__init__(name="api")

    def generate(self, request):
        res = super().generate(request)
        return res.model_copy(update={"engine": "api",
                                      "usage": UsageInfo(prompt_tokens=8, completion_tokens=5)})


def test_api_quota_generations_per_day(make_client, fake_processing, monkeypatch):
    monkeypatch.setattr(integrations, "get_engine", lambda name: TokenEngine())
    c = make_client(API_QUOTA_GENERATIONS_PER_DAY=2, API_QUOTA_TOKENS_PER_DAY=0)
    alice, bob = auth(c, "alice@example.com"), auth(c, "bob@example.com")
    cid = make_course(c, alice)
    doc = ready_document(c, alice, cid)
    for _ in range(2):
        assert generate(c, alice, cid, [doc], engine="api").status_code == 201
    r = generate(c, alice, cid, [doc], engine="api")
    body = assert_error(r, 429, "user_quota_exceeded")
    assert "2 générations par jour" in body["error"]["message"]
    assert 0 < int(r.headers["retry-after"]) <= 86_400
    # le moteur perso n'est pas concerné, ni les autres utilisateurs
    assert generate(c, alice, cid, [doc], engine="custom").status_code == 201
    bcid = make_course(c, bob)
    bdoc = ready_document(c, bob, bcid)
    assert generate(c, bob, bcid, [bdoc], engine="api").status_code == 201


def test_api_quota_tokens_per_day(make_client, fake_processing, monkeypatch):
    monkeypatch.setattr(integrations, "get_engine", lambda name: TokenEngine())
    c = make_client(API_QUOTA_GENERATIONS_PER_DAY=0, API_QUOTA_TOKENS_PER_DAY=10)
    alice = auth(c)
    cid = make_course(c, alice)
    doc = ready_document(c, alice, cid)
    assert generate(c, alice, cid, [doc], engine="api").status_code == 201  # 13 tokens consommés
    body = assert_error(generate(c, alice, cid, [doc], engine="api"), 429, "user_quota_exceeded")
    assert "10 tokens par jour" in body["error"]["message"]

    from app.models import ApiUsageDaily

    with c.app.state.sessionmaker() as db:
        row = db.query(ApiUsageDaily).one()
        assert (row.generations, row.tokens) == (1, 13)


# --------------------------------------------------------------------------- M2 : archives OOXML

def _zip(entries: dict[str, bytes], method=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=method) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_ooxml_limits_are_50mb_and_ratio_30():
    assert upload_validation._MAX_ZIP_UNCOMPRESSED == 50 * 1024 * 1024
    assert upload_validation._MAX_ZIP_RATIO == 30
    bomb = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w>" + b"a" * 3_000_000 + b"</w>"})
    assert len(bomb) * 30 < 3_000_000
    with pytest.raises(upload_validation.UploadRejected) as e:
        upload_validation.validate_upload("bombe.docx", bomb, 10 * 1024 * 1024)
    assert e.value.code == "invalid_file_content"
    honest = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": os.urandom(200_000)})
    assert upload_validation.validate_upload("ok.docx", honest, 10 * 1024 * 1024).extension == "docx"


def test_ooxml_bomb_rejected_by_api(client, alice):
    cid = make_course(client, alice)
    bomb = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"0" * 2_000_000})
    assert_error(upload(client, alice, cid, name="b.docx", data=bomb), 422, "invalid_file_content")


# --------------------------------------------------------------------------- M2 : sous-processus

LIMITS = SandboxLimits(timeout_s=60, memory_mb=0)


def test_sandbox_returns_result():
    assert run_isolated("sandbox_targets:echo", ("bonjour",), LIMITS) == {"echo": "bonjour"}


def test_sandbox_propagates_coded_errors():
    with pytest.raises(SandboxError) as e:
        run_isolated("sandbox_targets:raise_coded", (), LIMITS)
    assert e.value.code == "corrupt_file" and "corrompu" in e.value.message


def test_sandbox_timeout_kills_child():
    t0 = time.monotonic()
    with pytest.raises(SandboxError) as e:
        run_isolated("sandbox_targets:sleep_long", (60,), SandboxLimits(timeout_s=3, memory_mb=0))
    assert e.value.code == "timeout"
    assert time.monotonic() - t0 < 30


def test_sandbox_memory_limit():
    with pytest.raises(SandboxError) as e:
        run_isolated("sandbox_targets:allocate", (1500,), SandboxLimits(timeout_s=60, memory_mb=300))
    assert e.value.code in ("memory_limit", "resource_limit")


def test_upload_processed_in_subprocess_end_to_end(make_client):
    c = make_client(DOCUMENT_EXTRACTION_MODE="subprocess", DOCUMENT_EXTRACTION_TIMEOUT_S=120)
    assert c.app.state.extraction_sandbox is not None
    alice = auth(c)
    cid = make_course(c, alice)
    doc_id = ready_document(c, alice, cid, data=TXT * 5)  # vrai pipeline, dans un sous-processus
    chunks = c.get(f"{API}/documents/{doc_id}/chunks", headers=alice).json()
    assert chunks["total"] >= 1 and "Photosynthese" in chunks["items"][0]["text"]


def test_subprocess_timeout_marks_document_failed(make_client):
    c = make_client(DOCUMENT_EXTRACTION_MODE="subprocess")
    c.app.state.extraction_sandbox = SandboxLimits(timeout_s=0.01, memory_mb=0)
    alice = auth(c)
    cid = make_course(c, alice)
    r = upload(c, alice, cid)
    doc = c.get(f"{API}/documents/{r.json()['id']}", headers=alice).json()
    assert doc["status"] == "failed" and "limite de temps" in doc["error_message"]


def test_extraction_mode_auto():
    assert Settings(_env_file=None, APP_ENV="test").extraction_in_subprocess is False
    assert Settings(_env_file=None, APP_ENV="development").extraction_in_subprocess is True


# --------------------------------------------------------------------------- B2 : chemins masqués

@pytest.mark.parametrize("text", [
    r"Erreur : C:\Users\Lenovo\ml\checkpoints\w.pt introuvable",
    "FileNotFoundError: /home/qrya/ml/checkpoints/w.pt",
    r"accès refusé \\serveur\partage\modele.bin",
    "fichier C:/Users/x/secret.json",
])
def test_redact_paths(text):
    out = redact_paths(text)
    assert MASK in out and "Lenovo" not in out and "/home/" not in out and "partage" not in out
    assert "secret.json" not in out


def test_redact_keeps_urls_and_relative_names():
    msg = "Erreur HTTP 429 sur https://api.example.com/v1/messages (ml/checkpoints/m1/manifest.json)"
    assert redact_paths(msg) == msg


def test_engine_error_with_path_is_masked_for_client(client, alice, fake_processing, monkeypatch):
    class PathEngine(FakeTestEngine):
        def generate(self, request):
            raise EngineError(r"Chargement impossible : C:\Users\Lenovo\ml\checkpoints\w.pt", code="engine_error")

        def is_available(self):
            return True, ""

    monkeypatch.setattr(integrations, "get_engine", lambda name: PathEngine())
    cid = make_course(client, alice)
    doc = ready_document(client, alice, cid)
    body = assert_error(generate(client, alice, cid, [doc]), 502, "engine_error")
    assert "Lenovo" not in body["error"]["message"] and MASK in body["error"]["message"]
    hist = client.get(f"{API}/generations?status=failed", headers=alice).json()
    gen = client.get(f"{API}/generations/{hist['items'][0]['id']}", headers=alice).json()
    assert "Lenovo" not in (gen.get("error_message") or "")


def test_unavailable_reason_with_path_is_masked(client, alice, fake_processing, monkeypatch):
    from app.ai.base import EngineStatus

    reason = "fichier /srv/qrya/ml/checkpoints/x/manifest.json illisible"

    class Unavail(FakeTestEngine):
        def is_available(self):
            return False, reason

    monkeypatch.setattr(integrations, "list_engines",
                        lambda: [EngineStatus(name="custom", available=False, reason=reason)])
    engines = client.get(f"{API}/engines", headers=alice)
    assert engines.status_code == 200 and "/srv/" not in engines.text and MASK in engines.text

    monkeypatch.setattr(integrations, "get_engine", lambda name: Unavail())
    cid = make_course(client, alice)
    doc = ready_document(client, alice, cid)
    body = assert_error(generate(client, alice, cid, [doc]), 409, "engine_unavailable")
    assert "/srv/" not in body["error"]["message"]


# --------------------------------------------------------------------------- B3 : production

def test_production_requires_database_url_and_refuses_unsafe_values():
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY=GOOD_KEY)
    with pytest.raises(ValidationError, match="SQLite"):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY=GOOD_KEY, DATABASE_URL="sqlite:///x.db")
    with pytest.raises(ValidationError, match="exemple"):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY=GOOD_KEY,
                 DATABASE_URL="postgresql+psycopg://qrya:change-me-local-only@db:5432/qrya")
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, APP_ENV="production", SECRET_KEY="ab" * 30, DATABASE_URL=PG_URL)
    assert Settings(_env_file=None, APP_ENV="production", SECRET_KEY=GOOD_KEY, DATABASE_URL=PG_URL)


def test_production_reads_database_url_from_environment(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", GOOD_KEY)
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    assert Settings(_env_file=None).DATABASE_URL == PG_URL
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_production_disables_docs_and_openapi(tmp_path):
    s = Settings(_env_file=None, APP_ENV="production", SECRET_KEY=GOOD_KEY, DATABASE_URL=PG_URL,
                 STORAGE_DIR=tmp_path / "storage", LOG_LEVEL="WARNING")
    app = create_app(s)  # aucune connexion à la base n'est ouverte ici
    try:
        c = TestClient(app)
        assert c.get("/docs").status_code == 404
        assert c.get("/openapi.json").status_code == 404
        assert c.get(f"{API}/health").json() == {"status": "ok"}
    finally:
        app.state.engine.dispose()


def test_invalid_rate_rule_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, RATE_LIMIT_REGISTER="beaucoup")
    assert Rule.parse("10/3600") == Rule(10, 3600)


# --------------------------------------------------------------------------- B8 : inscription

def test_register_password_min_10_and_neutral_message(client):
    assert_error(client.post(f"{API}/auth/register", json={"email": "x@example.com", "password": "123456789"}),
                 422, "validation_error")
    register(client, "x@example.com", "1234567890")
    body = assert_error(client.post(f"{API}/auth/register", json={"email": "x@example.com", "password": GOOD}),
                        409, "email_taken")
    assert "existe déjà" not in body["error"]["message"]


# --------------------------------------------------------------------------- PATCH /me : jeton frais

def test_password_change_returns_fresh_token_and_revokes_others(client):
    old = register(client)["access_token"]
    other = _login(client, "alice@example.com", GOOD).json()["access_token"]  # autre session
    h = {"Authorization": f"Bearer {old}"}

    r = client.patch(f"{API}/me", json={"full_name": "Alice D."}, headers=h)
    assert r.status_code == 200 and r.json()["access_token"] is None  # pas de changement de mot de passe

    r = client.patch(f"{API}/me", json={"new_password": "nouveau-mdp-123", "current_password": GOOD}, headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["email"] == "alice@example.com"
    assert data["token_type"] == "bearer" and data["expires_in"] > 0 and data["access_token"]
    fresh = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.get(f"{API}/me", headers=fresh).status_code == 200
    assert_error(client.get(f"{API}/me", headers=h), 401, "invalid_token")
    assert_error(client.get(f"{API}/me", headers={"Authorization": f"Bearer {other}"}), 401, "invalid_token")


def test_new_password_min_10(client):
    h = auth(client)
    assert_error(client.patch(f"{API}/me", json={"new_password": "court-123", "current_password": GOOD},
                              headers=h), 422)


# --------------------------------------------------------------------------- Export Anki

@pytest.mark.parametrize("value, expected", [
    ("=SOMME(A1)", "'=SOMME(A1)"), ("+1", "'+1"), ("-2", "'-2"), ("@cmd", "'@cmd"),
    ("\t=1+1", "' =1+1"),
    ("\r@x", "' @x"), ("\n=1", "'=1"), ("Normal", "Normal"),
])
def test_anki_fields_neutralized_like_csv(value, expected):
    out = export_service._anki_field(value)
    assert out == expected
    assert "\t" not in out and "\n" not in out and "\r" not in out


def test_anki_export_api_neutralizes_formula(client, alice, fake_processing, fake_engine):
    cid = make_course(client, alice)
    doc = ready_document(client, alice, cid)
    gen = generate(client, alice, cid, [doc], item_type="flashcard", count=1).json()
    text = client.get(f"{API}/generations/{gen['id']}/export?format=anki", headers=alice).text
    data_lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    assert data_lines and all(not f.startswith(export_service._FORMULA_START)
                              for line in data_lines for f in line.split("\t"))
    assert "'=SOMME" in text
