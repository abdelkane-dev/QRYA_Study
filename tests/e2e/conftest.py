"""Fixtures e2e : lance l'API RÉELLE (uvicorn, Alembic, SQLite jetable) puis la teste en HTTP (httpx).

- `real_api` : API sans faux moteur (moteurs « api » et « custom » indisponibles).
- `fake_api` : API + FAUX moteur « custom » (TEST UNIQUEMENT, voir fake_engine_server.py).
- QRYA_E2E_BASE_URL=http://localhost:8000 : réutilise un serveur déjà lancé (pour `real_api`).

Lancer : cd backend && .venv\\Scripts\\python -m pytest ..\\tests\\e2e -v
"""
from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
API = "/api/v1"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _launch(tmp: Path, fake: bool):
    port = _free_port()
    env = {
        **os.environ,
        "APP_ENV": "test",
        "DATABASE_URL": f"sqlite:///{(tmp / 'e2e.db').as_posix()}",
        "STORAGE_DIR": str(tmp / "storage"),
        "SECRET_KEY": secrets.token_urlsafe(48),
        "LOG_LEVEL": "WARNING",
        "API_ENGINE_KEY": "",  # jamais de vraie clé dans les tests
        # Les tests créent beaucoup de comptes depuis 127.0.0.1 : on relève les plafonds anti-abus
        # (sans les désactiver) pour que la limitation par IP n'invalide pas la suite.
        "RATE_LIMIT_REGISTER": "100000/3600",
        "RATE_LIMIT_GENERATIONS": "100000/3600",
        "RATE_LIMIT_UPLOADS": "100000/3600",
    }
    env.pop("QRYA_CUSTOM_CHECKPOINT", None)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True,
                   capture_output=True)
    if fake:
        cmd = [sys.executable, str(ROOT / "tests" / "e2e" / "fake_engine_server.py"), str(port)]
    else:
        cmd = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"]
    proc = subprocess.Popen(cmd, cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if httpx.get(f"{url}{API}/engines", timeout=1).status_code in (200, 401):
                return proc, url
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    proc.kill()
    raise RuntimeError("API e2e non démarrée")


@pytest.fixture(scope="session")
def real_api(tmp_path_factory):
    if os.environ.get("QRYA_E2E_BASE_URL"):
        yield os.environ["QRYA_E2E_BASE_URL"].rstrip("/")
        return
    proc, url = _launch(tmp_path_factory.mktemp("real"), fake=False)
    yield url
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="session")
def fake_api(tmp_path_factory):
    proc, url = _launch(tmp_path_factory.mktemp("fake"), fake=True)
    yield url
    proc.terminate()
    proc.wait(10)


class Session:
    """Petit client authentifié (JWT Bearer, comme le fait le proxy Next)."""

    def __init__(self, base: str, email: str | None = None, password: str = "motdepasse-solide"):
        self.base = base
        self.http = httpx.Client(base_url=base + API, timeout=30)
        self.email = email or f"e2e-{secrets.token_hex(4)}@example.com"
        self.password = password
        self.reg = self.http.post("/auth/register", json={"email": self.email, "password": password,
                                                          "full_name": "Étudiante E2E"})
        assert self.reg.status_code == 201, self.reg.text
        self.token = self.reg.json()["access_token"]
        self.http.headers["Authorization"] = f"Bearer {self.token}"

    def get(self, *a, **k):
        return self.http.get(*a, **k)

    def post(self, *a, **k):
        return self.http.post(*a, **k)

    def patch(self, *a, **k):
        return self.http.patch(*a, **k)

    def delete(self, *a, **k):
        return self.http.delete(*a, **k)

    def wait_ready(self, doc_id: str, timeout: float = 20) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            d = self.get(f"/documents/{doc_id}").json()
            if d["status"] in ("ready", "failed"):
                return d
            time.sleep(0.3)
        raise AssertionError("document jamais prêt")


@pytest.fixture
def user(real_api):
    s = Session(real_api)
    yield s
    s.http.close()


@pytest.fixture
def fuser(fake_api):
    s = Session(fake_api)
    yield s
    s.http.close()


_THEMES = [
    ("photosynthese", "La photosynthese est le processus par lequel les plantes vertes transforment la lumiere en energie chimique dans les chloroplastes"),
    ("mitochondrie", "La mitochondrie est l'organite qui produit l'energie de la cellule sous forme d'ATP grace a la respiration cellulaire"),
    ("noyau", "Le noyau contient l'ADN de la cellule et controle la synthese des proteines ainsi que la division cellulaire"),
    ("ribosome", "Le ribosome assemble les acides amines pour fabriquer les proteines a partir de l'ARN messager"),
]
# Chaque thème fait > 800 caractères : le découpeur produit donc plusieurs passages distincts.
COURS_TXT = "\n\n".join(
    head + ". " + " ".join(f"Point {k} sur le theme {key}." for k in range(1, 26))
    for key, head in _THEMES
).encode()


def make_pdf_bytes() -> bytes:
    import fitz  # PyMuPDF (dépendance du pipeline documentaire)

    doc = fitz.open()
    page = doc.new_page()
    text = ("Chapitre 1. La photosynthese transforme la lumiere en energie chimique dans les chloroplastes. "
            "Les plantes vertes absorbent le dioxyde de carbone et rejettent de l'oxygene. " * 4)
    page.insert_textbox(fitz.Rect(50, 50, 550, 780), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data
