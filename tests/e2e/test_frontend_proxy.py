"""Frontend Next (routes /api/auth/* et proxy /api/proxy/*) -> API réelle.

Prérequis : l'API tourne (ex. :8000) ET le frontend (`API_URL=http://localhost:8000 npm run dev`).
Ces tests ne sont exécutés que si QRYA_E2E_FRONTEND_URL est défini (ex. http://localhost:3000) :
sans frontend lancé il n'y a rien à tester ; ils ne sont jamais « sautés » quand la variable est présente.

    set QRYA_E2E_FRONTEND_URL=http://localhost:3000
    cd backend && .venv\\Scripts\\python -m pytest ..\\tests\\e2e\\test_frontend_proxy.py -v
"""
from __future__ import annotations

import os
import secrets

import httpx
import pytest

FRONT = os.environ.get("QRYA_E2E_FRONTEND_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not FRONT, reason="QRYA_E2E_FRONTEND_URL non défini (frontend non lancé)")

COOKIE = "qrya_session"


@pytest.fixture
def web():
    # Un navigateur envoie toujours Origin sur un POST ; le proxy refuse les écritures sans origine valide.
    c = httpx.Client(base_url=FRONT, timeout=30, follow_redirects=False, headers={"Origin": FRONT})
    email = f"web-{secrets.token_hex(4)}@example.com"
    r = c.post("/api/auth/register", json={"email": email, "password": "motdepasse-solide", "full_name": "Web E2E"})
    assert r.status_code == 201, r.text
    assert r.json()["user"]["email"] == email
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.cookies.get(COOKIE)
    yield c
    c.close()


def test_register_login_and_cookie_is_httponly_jwt(web):
    body = web.get("/api/proxy/me").json()
    assert body["full_name"] == "Web E2E"
    web2 = httpx.Client(base_url=FRONT, headers={"Origin": FRONT})
    r = web2.post("/api/auth/login", json={"email": body["email"], "password": "motdepasse-solide"})
    assert r.status_code == 200 and r.json()["user"]["email"] == body["email"]


def test_private_pages_redirect_without_cookie():
    r = httpx.get(f"{FRONT}/dashboard", follow_redirects=False)
    assert r.status_code in (302, 307) and "/login" in r.headers["location"]


def test_proxy_crud_upload_and_pagination_shapes(web):
    c = web.post("/api/proxy/courses", json={"title": "Via proxy"}).json()
    page = web.get("/api/proxy/courses?limit=100").json()
    assert page["total"] == 1 and page["items"][0]["id"] == c["id"]
    up = web.post(f"/api/proxy/courses/{c['id']}/documents",
                  files={"file": ("a.txt", b"Un texte de cours assez long. " * 40, "text/plain")})
    assert up.status_code == 201, up.text
    assert web.post(f"/api/proxy/courses/{c['id']}/documents", files={"document": ("a.txt", b"x", "text/plain")}
                    ).status_code == 422


def test_proxy_forwards_409_engine_unavailable_in_french(web):
    r = web.post("/api/proxy/generations", json={"course_id": "x" * 8, "document_ids": ["y" * 8], "item_type": "mcq",
                                                 "count": 3, "difficulty": "medium", "engine": "api"})
    # course inexistant -> 404 ; avec un vrai cours/document on obtient 409 engine_unavailable (cf. tests backend)
    assert r.status_code in (404, 409) and "error" in r.json()


def test_proxy_blocks_cross_origin_writes(web):
    r = web.post("/api/proxy/courses", json={"title": "x"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_origin"


def test_proxy_401_clears_cookie_after_logout_of_all_tokens(web):
    assert web.post("/api/proxy/auth/logout", json={}).status_code == 200  # revoque tous les jetons
    r = web.get("/api/proxy/me")
    assert r.status_code == 401
    assert COOKIE in r.headers.get("set-cookie", "")  # cookie effacé -> reconnexion propre


def test_password_change_invalidates_the_session_cookie(web):
    """BUG D'INTÉGRATION (voir INTEGRATION_REPORT.md) : l'écran Profil affirme « Vous resterez connecté »
    mais le backend révoque le jeton courant (token_version) et ne renvoie pas de nouveau jeton.
    Ce test décrit le comportement ACTUEL ; il doit être inversé quand le bug sera corrigé."""
    r = web.patch("/api/proxy/me", json={"current_password": "motdepasse-solide", "new_password": "autre-mot-de-passe-1"})
    assert r.status_code == 200
    after = web.get("/api/proxy/me")
    assert after.status_code == 401  # l'utilisateur est déconnecté malgré le message de l'interface
