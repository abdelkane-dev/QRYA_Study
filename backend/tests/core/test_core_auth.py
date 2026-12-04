from __future__ import annotations

import time

import jwt

from helpers_core import API, assert_error, register

GOOD = "motdepasse-solide"


def test_register_login_me(client):
    data = register(client, "Alice@Example.com", GOOD, "  Alice   Diarra ")
    assert data["token_type"] == "bearer" and data["access_token"]
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["full_name"] == "Alice Diarra"
    assert "password_hash" not in data["user"]

    r = client.post(f"{API}/auth/login", json={"email": "alice@example.com", "password": GOOD})
    assert r.status_code == 200
    me = client.get(f"{API}/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "alice@example.com"


def test_register_duplicate_and_invalid(client):
    register(client)
    assert_error(client.post(f"{API}/auth/register", json={"email": "alice@example.com", "password": GOOD}),
                 409, "email_taken")
    assert_error(client.post(f"{API}/auth/register", json={"email": "x@example.com", "password": "court"}),
                 422, "validation_error")
    assert_error(client.post(f"{API}/auth/register", json={"email": "pas-un-email", "password": GOOD}), 422)
    assert_error(client.post(f"{API}/auth/register",
                             json={"email": "y@example.com", "password": GOOD, "is_admin": True}), 422)


def test_login_wrong_password_same_message_as_unknown_user(client):
    register(client)
    a = assert_error(client.post(f"{API}/auth/login", json={"email": "alice@example.com", "password": "mauvais!!"}),
                     401, "invalid_credentials")
    b = assert_error(client.post(f"{API}/auth/login", json={"email": "inconnu@example.com", "password": "x"}),
                     401, "invalid_credentials")
    assert a["error"]["message"] == b["error"]["message"]  # pas d'énumération des comptes


def test_private_routes_require_token(client):
    for method, path in [("get", "/me"), ("get", "/courses"), ("get", "/dashboard"), ("get", "/progress"),
                         ("get", "/engines"), ("get", "/generations"), ("get", "/attempts"),
                         ("post", "/auth/logout")]:
        r = getattr(client, method)(f"{API}{path}")
        assert_error(r, 401, "not_authenticated")
        assert r.headers.get("www-authenticate") == "Bearer"


def test_invalid_and_expired_and_tampered_tokens(client, settings):
    data = register(client)
    assert_error(client.get(f"{API}/me", headers={"Authorization": "Bearer abc.def.ghi"}), 401, "invalid_token")
    now = int(time.time())
    expired = jwt.encode({"sub": data["user"]["id"], "ver": 0, "type": "access", "iat": now - 7200,
                          "exp": now - 3600}, settings.SECRET_KEY.get_secret_value(), algorithm="HS256")
    assert_error(client.get(f"{API}/me", headers={"Authorization": f"Bearer {expired}"}), 401, "invalid_token")
    forged = jwt.encode({"sub": data["user"]["id"], "ver": 0, "type": "access", "iat": now, "exp": now + 3600},
                        "une-autre-cle-secrete-de-plus-de-32-car", algorithm="HS256")
    assert_error(client.get(f"{API}/me", headers={"Authorization": f"Bearer {forged}"}), 401, "invalid_token")
    none_alg = jwt.encode({"sub": data["user"]["id"], "ver": 0, "type": "access", "iat": now, "exp": now + 3600},
                          None, algorithm="none")
    assert_error(client.get(f"{API}/me", headers={"Authorization": f"Bearer {none_alg}"}), 401, "invalid_token")


def test_logout_invalidates_token(client):
    token = register(client)["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.post(f"{API}/auth/logout", headers=h).status_code == 200
    assert_error(client.get(f"{API}/me", headers=h), 401, "invalid_token")


def test_patch_me(client):
    token = register(client)["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    r = client.patch(f"{API}/me", json={"full_name": "Alice D."}, headers=h)
    assert r.status_code == 200 and r.json()["full_name"] == "Alice D."
    # changer l'email exige le mot de passe actuel
    assert_error(client.patch(f"{API}/me", json={"email": "new@example.com"}, headers=h), 422)
    assert_error(client.patch(f"{API}/me", json={"email": "new@example.com", "current_password": "faux-mdp"},
                              headers=h), 401, "invalid_credentials")
    register(client, "bob@example.com")
    assert_error(client.patch(f"{API}/me", json={"email": "bob@example.com", "current_password": GOOD},
                              headers=h), 409, "email_taken")
    r = client.patch(f"{API}/me", json={"new_password": "nouveau-mdp-123", "current_password": GOOD}, headers=h)
    assert r.status_code == 200
    # le changement de mot de passe invalide les anciens jetons
    assert_error(client.get(f"{API}/me", headers=h), 401, "invalid_token")
    assert client.post(f"{API}/auth/login", json={"email": "alice@example.com",
                                                  "password": "nouveau-mdp-123"}).status_code == 200


def test_uniform_errors_for_unknown_route_and_method(client):
    assert_error(client.get(f"{API}/n-existe-pas"), 404, "not_found")
    assert_error(client.put(f"{API}/auth/login", json={}), 405, "method_not_allowed")
    assert client.get(f"{API}/health").json() == {"status": "ok"}


def test_cors_allows_configured_origin_only(client):
    ok = client.options(f"{API}/courses", headers={"Origin": "http://localhost:3000",
                                                   "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options(f"{API}/courses", headers={"Origin": "http://evil.example",
                                                    "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers
