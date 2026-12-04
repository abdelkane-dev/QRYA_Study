"""Fonctions utilitaires partagées des tests backend-core."""
from __future__ import annotations

API = "/api/v1"
TXT = b"Photosynthese des plantes vertes.\n\nMitochondrie produit l'energie.\n\nNoyau contient l'ADN.\n"


def register(client, email="alice@example.com", password="motdepasse-solide", full_name="Alice"):
    r = client.post(f"{API}/auth/register", json={"email": email, "password": password, "full_name": full_name})
    assert r.status_code == 201, r.text
    return r.json()


def auth(client, email="alice@example.com", password="motdepasse-solide") -> dict:
    token = register(client, email, password)["access_token"]
    return {"Authorization": f"Bearer {token}"}


def make_course(client, headers, title="Biologie") -> str:
    r = client.post(f"{API}/courses", json={"title": title}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(client, headers, course_id, name="cours.txt", data=TXT, content_type="text/plain"):
    return client.post(f"{API}/courses/{course_id}/documents", headers=headers,
                       files={"file": (name, data, content_type)})


def ready_document(client, headers, course_id, data=TXT) -> str:
    r = upload(client, headers, course_id, data=data)
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    doc = client.get(f"{API}/documents/{doc_id}", headers=headers).json()
    assert doc["status"] == "ready", doc
    return doc_id


def generate(client, headers, course_id, doc_ids, item_type="mcq", count=3, engine="custom"):
    return client.post(f"{API}/generations", headers=headers, json={
        "course_id": course_id, "document_ids": doc_ids, "item_type": item_type, "count": count,
        "difficulty": "medium", "engine": engine, "language": "fr"})


def assert_error(resp, status: int, code: str | None = None):
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}, body
    if code:
        assert body["error"]["code"] == code, body
    return body
