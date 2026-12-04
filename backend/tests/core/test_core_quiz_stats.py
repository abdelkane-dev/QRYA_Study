from __future__ import annotations

import pytest

from helpers_core import API, assert_error, generate, make_course, ready_document


@pytest.fixture
def quiz(client, alice, fake_processing, fake_engine):
    cid = make_course(client, alice)
    doc_id = ready_document(client, alice, cid)

    def _make(item_type="mcq", count=3):
        r = generate(client, alice, cid, [doc_id], item_type, count)
        assert r.status_code == 201, r.text
        return r.json()

    _make.course_id = cid
    return _make


def _attempt(client, headers, gen_id, answers, duration=60):
    return client.post(f"{API}/generations/{gen_id}/attempts", headers=headers,
                       json={"answers": answers, "duration_seconds": duration})


def test_mcq_server_side_grading(client, alice, quiz):
    gen = quiz("mcq", 3)
    q = gen["items"]
    wrong = next(o for o in q[1]["options"] if o != q[1]["correct_answer"])
    r = _attempt(client, alice, gen["id"], [
        {"question_id": q[0]["id"], "answer": q[0]["correct_answer"].upper()},  # insensible à la casse
        {"question_id": q[1]["id"], "answer": wrong},
        # q[2] sans réponse
    ], duration=95)
    assert r.status_code == 201, r.text
    a = r.json()
    assert (a["total_count"], a["correct_count"], a["incorrect_count"], a["unanswered_count"]) == (3, 1, 1, 1)
    assert a["score"] == pytest.approx(33.33, abs=0.01) and a["duration_seconds"] == 95
    res = {x["question_id"]: x for x in a["results"]}
    assert res[q[0]["id"]]["status"] == "correct" and res[q[1]["id"]]["status"] == "incorrect"
    assert res[q[1]["id"]]["correct_answer"] == q[1]["correct_answer"]
    assert res[q[2]["id"]]["status"] == "unanswered" and a["submitted_at"]


def test_client_cannot_cheat_with_fake_score(client, alice, quiz):
    gen = quiz("mcq", 2)
    r = client.post(f"{API}/generations/{gen['id']}/attempts", headers=alice,
                    json={"answers": [], "duration_seconds": 1, "score": 100})
    assert_error(r, 422)


def test_true_false_and_open_self_assessment(client, alice, quiz):
    tf = quiz("true_false", 2)
    items = tf["items"]
    a = _attempt(client, alice, tf["id"], [{"question_id": items[0]["id"], "answer": True},
                                           {"question_id": items[1]["id"], "answer": "faux"}]).json()
    assert a["correct_count"] == 1 and a["incorrect_count"] == 1 and a["score"] == 50.0

    op = quiz("open", 2)
    items = op["items"]
    a = _attempt(client, alice, op["id"], [
        {"question_id": items[0]["id"], "answer": "ma réponse", "self_assessment": "correct"},
        {"question_id": items[1]["id"], "answer": "je ne sais pas"},  # pas d'auto-évaluation
    ]).json()
    assert a["correct_count"] == 1 and a["unanswered_count"] == 1 and a["self_assessed_count"] == 1


def test_attempt_errors(client, alice, bob, quiz):
    gen = quiz("mcq", 2)
    assert_error(_attempt(client, alice, gen["id"], [{"question_id": "inconnue", "answer": "x"}]),
                 422, "unknown_question")
    qid = gen["items"][0]["id"]
    assert_error(_attempt(client, alice, gen["id"], [{"question_id": qid, "answer": "a"},
                                                     {"question_id": qid, "answer": "b"}]), 422)
    assert_error(client.post(f"{API}/generations/{gen['id']}/attempts", headers=alice,
                             json={"answers": [], "duration_seconds": -5}), 422)
    flash = quiz("flashcard", 2)
    assert_error(_attempt(client, alice, flash["id"], []), 409, "not_a_quiz")
    assert_error(_attempt(client, bob, gen["id"], []), 404)  # quiz d'Alice


def test_attempt_history_and_isolation(client, alice, bob, quiz):
    gen = quiz("mcq", 2)
    first = _attempt(client, alice, gen["id"], []).json()
    _attempt(client, alice, gen["id"], [{"question_id": i["id"], "answer": i["correct_answer"]}
                                         for i in gen["items"]])
    hist = client.get(f"{API}/attempts", headers=alice).json()
    assert hist["total"] == 2 and hist["items"][0]["score"] == 100.0
    assert client.get(f"{API}/attempts?generation_id={gen['id']}", headers=alice).json()["total"] == 2
    detail = client.get(f"{API}/attempts/{first['id']}", headers=alice).json()
    assert detail["score"] == 0.0 and len(detail["results"]) == 2
    assert client.get(f"{API}/attempts", headers=bob).json()["total"] == 0
    assert_error(client.get(f"{API}/attempts/{first['id']}", headers=bob), 404)


def test_dashboard_and_progress_from_real_data(client, alice, bob, quiz):
    empty = client.get(f"{API}/dashboard", headers=alice).json()
    assert empty["attempts_count"] == 0 and empty["average_score"] is None and empty["accuracy"] is None

    gen = quiz("mcq", 2)
    quiz("flashcard", 2)
    items = gen["items"]
    _attempt(client, alice, gen["id"], [{"question_id": items[0]["id"], "answer": items[0]["correct_answer"]}],
             duration=30)                                             # 1/2 → 50 %
    _attempt(client, alice, gen["id"], [{"question_id": i["id"], "answer": i["correct_answer"]} for i in items],
             duration=40)                                             # 2/2 → 100 %

    d = client.get(f"{API}/dashboard", headers=alice).json()
    assert d["courses_count"] == 1 and d["documents_count"] == 1 and d["documents_by_status"]["ready"] == 1
    assert d["generations_count"] == 2 and d["generations_by_type"] == {"mcq": 1, "flashcard": 1}
    assert d["flashcards_count"] == 2 and d["questions_count"] == 2
    assert d["attempts_count"] == 2 and d["average_score"] == 75.0 and d["best_score"] == 100.0
    # Règle unique : une non répondue compte comme fausse (score ET accuracy). 3 correctes / 4 posées.
    assert d["questions_answered"] == 3 and d["questions_asked"] == 4 and d["correct_answers"] == 3
    assert d["accuracy"] == 75.0 == d["average_score"]
    assert d["study_seconds"] == 70 and len(d["recent_attempts"]) == 2

    p = client.get(f"{API}/progress", headers=alice).json()
    c = p["courses"][0]
    assert c["course_id"] == quiz.course_id and c["attempts_count"] == 2
    assert c["average_score"] == 75.0 and c["best_score"] == 100.0 and c["last_score"] == 100.0
    assert c["study_seconds"] == 70
    assert c["questions_answered"] == 3 and c["questions_asked"] == 4 and c["accuracy"] == 75.0
    assert len(p["daily"]) == 1 and p["daily"][0]["attempts"] == 2
    assert p["by_item_type"] == [{"item_type": "mcq", "answered": 3, "asked": 4, "correct": 3,
                                 "accuracy": 75.0}]

    other = client.get(f"{API}/dashboard", headers=bob).json()
    assert other["attempts_count"] == 0 and other["courses_count"] == 0
    assert client.get(f"{API}/progress", headers=bob).json()["courses"] == []
