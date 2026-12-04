from __future__ import annotations

from helpers_core import API, assert_error, make_course


def test_course_crud(client, alice):
    cid = make_course(client, alice, "  Biologie   cellulaire ")
    got = client.get(f"{API}/courses/{cid}", headers=alice).json()
    assert got["title"] == "Biologie cellulaire" and got["document_count"] == 0

    r = client.patch(f"{API}/courses/{cid}", json={"description": "Semestre 1"}, headers=alice)
    assert r.status_code == 200 and r.json()["description"] == "Semestre 1"
    assert r.json()["title"] == "Biologie cellulaire"

    make_course(client, alice, "Chimie")
    page = client.get(f"{API}/courses?limit=1", headers=alice).json()
    assert page["total"] == 2 and len(page["items"]) == 1

    assert client.delete(f"{API}/courses/{cid}", headers=alice).status_code == 204
    assert_error(client.get(f"{API}/courses/{cid}", headers=alice), 404, "not_found")


def test_course_validation(client, alice):
    assert_error(client.post(f"{API}/courses", json={"title": "   "}, headers=alice), 422)
    assert_error(client.post(f"{API}/courses", json={"title": "x" * 201}, headers=alice), 422)
    assert_error(client.post(f"{API}/courses", json={"title": "ok", "user_id": "autre"}, headers=alice), 422)
    assert_error(client.get(f"{API}/courses?limit=1000", headers=alice), 422)


def test_course_isolation_between_users(client, alice, bob):
    cid = make_course(client, alice)
    assert client.get(f"{API}/courses", headers=bob).json()["total"] == 0
    assert_error(client.get(f"{API}/courses/{cid}", headers=bob), 404)
    assert_error(client.patch(f"{API}/courses/{cid}", json={"title": "pirate"}, headers=bob), 404)
    assert_error(client.delete(f"{API}/courses/{cid}", headers=bob), 404)
    assert client.get(f"{API}/courses/{cid}", headers=alice).json()["title"] == "Biologie"
