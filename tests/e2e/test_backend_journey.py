"""Parcours complet contre l'API RÉELLE (uvicorn + Alembic + SQLite), vu comme le frontend le consomme.

Les tests qui utilisent `fuser` / `_fake_quiz` passent par le FAUX moteur (TEST UNIQUEMENT) ;
les autres n'en ont aucun. Chaque assertion correspond à une hypothèse de frontend/src/lib/api.ts.
"""
from __future__ import annotations

import httpx
import pytest
from conftest import COURS_TXT, Session, make_pdf_bytes


def _course(s, title="Biologie"):
    r = s.post("/courses", json={"title": title, "description": "cours de test"})
    assert r.status_code == 201, r.text
    return r.json()


def _doc(s, course_id, name="cours.txt", data=COURS_TXT, ctype="text/plain", field="file"):
    return s.post(f"/courses/{course_id}/documents", files={field: (name, data, ctype)})


def _fake_quiz(s, item_type="mcq", count=3, text=COURS_TXT):
    c = _course(s)
    d = _doc(s, c["id"], data=text).json()
    assert s.wait_ready(d["id"])["status"] == "ready"
    r = s.post("/generations", json={"course_id": c["id"], "document_ids": [d["id"]], "item_type": item_type,
                                     "count": count, "difficulty": "medium", "engine": "custom", "language": "fr"})
    assert r.status_code == 201, r.text
    return r.json()


# ----------------------------------------------------------------------------- Auth

def test_register_returns_token_and_user(real_api):
    r = httpx.post(f"{real_api}/api/v1/auth/register",
                   json={"email": "reg1@example.com", "password": "motdepasse-solide"})
    assert r.status_code == 201
    b = r.json()
    # frontend (auth-backend.ts) lit access_token, expires_in et user
    assert isinstance(b["access_token"], str) and isinstance(b["expires_in"], int) and b["token_type"] == "bearer"
    assert set(b["user"]) == {"id", "email", "full_name", "created_at"}


def test_login_me_update(user):
    me = user.get("/me")
    assert me.status_code == 200 and me.json()["email"] == user.email
    r = user.patch("/me", json={"full_name": "Nouveau Nom"})
    assert r.status_code == 200 and r.json()["full_name"] == "Nouveau Nom"
    # changer l'email sans mot de passe actuel -> 422 (le frontend doit envoyer current_password)
    assert user.patch("/me", json={"email": "autre@example.com"}).status_code == 422


def test_duplicate_register_is_409_enveloped(real_api):
    body = {"email": "dup@example.com", "password": "motdepasse-solide"}
    assert httpx.post(f"{real_api}/api/v1/auth/register", json=body).status_code == 201
    r = httpx.post(f"{real_api}/api/v1/auth/register", json=body)
    assert r.status_code == 409 and set(r.json()["error"]) == {"code", "message"}


def test_wrong_password_and_unknown_email_same_response(real_api):
    httpx.post(f"{real_api}/api/v1/auth/register", json={"email": "who@example.com", "password": "motdepasse-solide"})
    a = httpx.post(f"{real_api}/api/v1/auth/login", json={"email": "who@example.com", "password": "mauvais-mot-de-passe"})
    b = httpx.post(f"{real_api}/api/v1/auth/login", json={"email": "nobody@example.com", "password": "mauvais-mot-de-passe"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_validation_error_is_enveloped_422(real_api):
    r = httpx.post(f"{real_api}/api/v1/auth/register", json={"email": "pas-un-email", "password": "x"})
    assert r.status_code == 422 and "error" in r.json()


def test_logout_revokes_token(user):
    assert user.post("/auth/logout").status_code == 200
    assert user.get("/me").status_code == 401


# ----------------------------------------------------------------------------- Cours / documents

def test_course_crud_and_page_shape(user):
    c = _course(user)
    assert set(c) == {"id", "title", "description", "created_at", "updated_at", "document_count"}
    page = user.get("/courses", params={"limit": 100}).json()
    assert set(page) == {"items", "total", "limit", "offset"} and page["total"] == 1
    assert user.patch(f"/courses/{c['id']}", json={"title": "Bio 2"}).json()["title"] == "Bio 2"
    assert user.delete(f"/courses/{c['id']}").status_code == 204
    assert user.get(f"/courses/{c['id']}").status_code == 404


def test_upload_txt_becomes_ready_with_chunks(user):
    c = _course(user)
    r = _doc(user, c["id"])
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] in ("uploaded", "processing", "ready")
    done = user.wait_ready(d["id"])
    assert done["status"] == "ready" and done["chunk_count"] >= 1 and done["extension"] == "txt"
    chunks = user.get(f"/documents/{d['id']}/chunks", params={"limit": 50}).json()
    assert chunks["total"] == done["chunk_count"] and chunks["items"][0]["text"]
    assert user.get(f"/courses/{c['id']}").json()["document_count"] == 1


def test_upload_pdf_becomes_ready(user):
    c = _course(user)
    r = _doc(user, c["id"], "cours.pdf", make_pdf_bytes(), "application/pdf")
    assert r.status_code == 201, r.text
    done = user.wait_ready(r.json()["id"])
    assert done["status"] == "ready", done
    assert done["page_count"] == 1 and done["chunk_count"] >= 1


def test_upload_wrong_multipart_field_is_422(user):
    # le frontend envoie le champ « file » ; tout autre nom est refusé
    c = _course(user)
    assert _doc(user, c["id"], field="document").status_code == 422


def test_upload_rejects_exe_and_fake_pdf(user):
    c = _course(user)
    exe = _doc(user, c["id"], "virus.exe", b"MZ\x90\x00", "application/octet-stream")
    assert exe.status_code in (400, 415) and "error" in exe.json()
    fake = _doc(user, c["id"], "faux.pdf", b"ceci n'est pas un pdf", "application/pdf")
    assert fake.status_code in (400, 415, 422) and "error" in fake.json()


def test_other_user_gets_404(real_api, user):
    c = _course(user)
    d = _doc(user, c["id"]).json()
    other = Session(real_api)
    assert other.get(f"/documents/{d['id']}").status_code == 404
    assert other.get(f"/courses/{c['id']}").status_code == 404


# ----------------------------------------------------------------------------- Moteurs réels (sans faux)

def test_engines_real_both_unavailable_with_reason(user):
    engines = user.get("/engines").json()
    assert isinstance(engines, list) and {e["name"] for e in engines} == {"api", "custom"}
    for e in engines:
        assert set(e) == {"name", "available", "reason", "model"}
        assert e["available"] is False and e["reason"]


def test_generation_with_unavailable_engine_is_409_engine_unavailable(user):
    c = _course(user)
    d = _doc(user, c["id"]).json()
    user.wait_ready(d["id"])
    r = user.post("/generations", json={"course_id": c["id"], "document_ids": [d["id"]], "item_type": "mcq",
                                        "count": 3, "difficulty": "medium", "engine": "api", "language": "fr"})
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "engine_unavailable" and "Traceback" not in err["message"]


def test_generation_rejects_bad_payloads(user):
    r = user.post("/generations", json={"course_id": "x", "document_ids": [], "item_type": "mcq", "engine": "api"})
    assert r.status_code == 422
    r = user.post("/generations", json={"course_id": "x", "document_ids": ["a"], "item_type": "mcq", "engine": "gpt"})
    assert r.status_code == 422


# ----------------------------------------------------------------------------- Parcours avec FAUX moteur (TEST)

@pytest.mark.parametrize("item_type", ["mcq", "true_false", "open", "flashcard", "summary"])
def test_fake_generation_shape_matches_frontend_types(fuser, item_type):
    gen = _fake_quiz(fuser, item_type, 3)
    assert gen["status"] == "completed" and gen["item_count"] == len(gen["items"]) >= 1
    assert gen["engine"] == "custom" and isinstance(gen["usage"], dict)
    required = {"mcq": {"question", "options", "correct_answer"}, "true_false": {"statement", "correct_answer"},
                "open": {"question", "expected_answer", "key_points"}, "flashcard": {"front", "back"},
                "summary": {"heading", "content", "bullet_points"}}[item_type]
    for it in gen["items"]:
        assert it["type"] == item_type and required <= set(it) and it["id"] and isinstance(it["position"], int)
        assert "explanation" in it


def test_hide_answers_for_quiz_mode(fuser):
    gen = _fake_quiz(fuser, "mcq", 2)
    hidden = fuser.get(f"/generations/{gen['id']}", params={"hide_answers": "true"}).json()
    assert all(it.get("correct_answer") is None for it in hidden["items"])


def test_quiz_attempt_history_progress_and_exports(fuser):
    gen = _fake_quiz(fuser, "mcq", 3)
    items = gen["items"]
    answers = [{"question_id": items[0]["id"], "answer": items[0]["correct_answer"]},
               {"question_id": items[1]["id"], "answer": "x"}]  # la 3e reste sans réponse
    r = fuser.post(f"/generations/{gen['id']}/attempts", json={"answers": answers, "duration_seconds": 30})
    assert r.status_code == 201, r.text
    att = r.json()
    assert (att["correct_count"], att["incorrect_count"], att["unanswered_count"]) == (1, 1, len(items) - 2)
    assert len(att["results"]) == len(items)

    # /attempts : paramètres limit et generation_id utilisés par le frontend
    lst = fuser.get("/attempts", params={"limit": 50, "generation_id": gen["id"]}).json()
    assert lst["total"] == 1 and lst["items"][0]["id"] == att["id"]
    assert fuser.get("/attempts", params={"generation_id": "inexistant"}).json()["total"] == 0
    assert fuser.get(f"/attempts/{att['id']}").json()["id"] == att["id"]

    dash = fuser.get("/dashboard").json()
    assert dash["attempts_count"] == 1 and dash["recent_attempts"][0]["id"] == att["id"]
    prog = fuser.get("/progress").json()
    assert prog["courses"][0]["attempts_count"] == 1 and prog["by_item_type"] and prog["daily"]

    for fmt, ctype in (("csv", "text/csv"), ("anki", "text/"), ("json", "application/json")):
        e = fuser.get(f"/generations/{gen['id']}/export", params={"format": fmt})
        assert e.status_code == 200 and ctype in e.headers["content-type"]
        assert "attachment" in e.headers["content-disposition"]
    assert fuser.get(f"/generations/{gen['id']}/export", params={"format": "pdf"}).status_code == 422


def test_score_scale_is_0_to_100(fuser):
    """Le backend renvoie des scores 0-100 (frontend : scorePercent tolère 0-1 ET 0-100, ambigu pour 0 < score <= 1)."""
    gen = _fake_quiz(fuser, "mcq", 3)
    answers = [{"question_id": it["id"], "answer": it["correct_answer"]} for it in gen["items"]]
    att = fuser.post(f"/generations/{gen['id']}/attempts", json={"answers": answers, "duration_seconds": 12}).json()
    assert att["score"] == 100.0 and att["correct_count"] == 3
    assert fuser.get("/dashboard").json()["average_score"] == 100.0


def test_accuracy_scale_vs_score_scale(fuser):
    """Documente l'échelle de `accuracy` (0-1 ou 0-100) : voir docs/INTEGRATION_REPORT.md."""
    gen = _fake_quiz(fuser, "mcq", 4)
    it = gen["items"]
    answers = [{"question_id": it[0]["id"], "answer": it[0]["correct_answer"]},
               {"question_id": it[1]["id"], "answer": "mauvaise réponse"}]
    fuser.post(f"/generations/{gen['id']}/attempts", json={"answers": answers, "duration_seconds": 5})
    dash = fuser.get("/dashboard").json()
    prog = fuser.get("/progress").json()
    assert dash["questions_answered"] == 2 and dash["correct_answers"] == 1
    # Règle backend : une question non répondue compte comme fausse -> 1 bonne sur 4 posées = 25 %
    assert dash["accuracy"] == 25.0
    assert prog["courses"][0]["accuracy"] == dash["accuracy"]
    assert prog["by_item_type"][0]["accuracy"] == dash["accuracy"]


def test_open_question_self_assessment_and_true_false(fuser):
    op = _fake_quiz(fuser, "open", 2)
    answers = [{"question_id": op["items"][0]["id"], "answer": "ma réponse", "self_assessment": "correct"}]
    att = fuser.post(f"/generations/{op['id']}/attempts", json={"answers": answers, "duration_seconds": 3}).json()
    assert att["self_assessed_count"] == 1 and att["correct_count"] == 1
    tf = _fake_quiz(fuser, "true_false", 2)
    answers = [{"question_id": it["id"], "answer": True} for it in tf["items"]]
    att = fuser.post(f"/generations/{tf['id']}/attempts", json={"answers": answers, "duration_seconds": 3}).json()
    assert att["correct_count"] == len(tf["items"])


def test_flashcards_have_no_attempt_endpoint(fuser):
    """Flashcards/résumé : pas de tentative possible (409 not_a_quiz) ; le frontend les suit en session seulement."""
    gen = _fake_quiz(fuser, "flashcard", 2)
    r = fuser.post(f"/generations/{gen['id']}/attempts", json={"answers": [], "duration_seconds": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_a_quiz"


def test_generation_list_filters(fuser):
    gen = _fake_quiz(fuser, "mcq", 2)
    page = fuser.get("/generations", params={"limit": 50, "course_id": gen["course_id"]}).json()
    assert page["total"] == 1 and "items" not in page["items"][0]  # le résumé ne contient pas les items
    assert fuser.get("/generations", params={"item_type": "summary"}).json()["total"] == 0
    assert fuser.get("/generations", params={"status": "failed"}).json()["total"] == 0


def test_csv_export_neutralises_formulas(fuser):
    gen = _fake_quiz(fuser, "flashcard", 2)
    csv = fuser.get(f"/generations/{gen['id']}/export", params={"format": "csv"}).text
    assert "=SOMME" in csv  # le faux moteur injecte une formule
    assert "\n=SOMME" not in csv and ",=SOMME" not in csv and '"=SOMME' not in csv


# ----------------------------------------------------------------------------- Divers

def test_password_change_revokes_current_token(user):
    """Le backend révoque TOUS les jetons (dont le courant) au changement de mot de passe, sans en émettre un nouveau."""
    r = user.patch("/me", json={"current_password": user.password, "new_password": "autre-mot-de-passe-1"})
    assert r.status_code == 200
    assert user.get("/me").status_code == 401
    ok = httpx.post(f"{user.base}/api/v1/auth/login", json={"email": user.email, "password": "autre-mot-de-passe-1"})
    assert ok.status_code == 200


def test_oversized_upload_is_413_enveloped(real_api):
    """MAX_UPLOAD_MB=20 par défaut : 21 Mo -> 413 avec l'enveloppe d'erreur standard."""
    s = Session(real_api)
    c = _course(s)
    r = _doc(s, c["id"], "gros.txt", b"a" * (21 * 1024 * 1024))
    assert r.status_code == 413 and set(r.json()["error"]) == {"code", "message"}
