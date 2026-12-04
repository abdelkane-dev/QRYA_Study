from __future__ import annotations

import csv
import io
import json

import pytest

from app.services import integrations
from fakes_core import FAKE_MODEL, CrashingEngine, FailingEngine, UnavailableEngine, WrongTypeEngine
from helpers_core import API, assert_error, generate, make_course, ready_document, upload


@pytest.fixture
def setup(client, alice, fake_processing, fake_engine):
    cid = make_course(client, alice)
    doc_id = ready_document(client, alice, cid)
    return cid, doc_id


def test_engines_endpoint_real_registry(client, alice):
    r = client.get(f"{API}/engines", headers=alice)
    assert r.status_code == 200
    names = {e["name"] for e in r.json()}
    assert names == {"api", "custom"}
    for e in r.json():
        assert isinstance(e["available"], bool)
        if not e["available"]:
            assert e["reason"]  # un moteur indisponible le dit clairement


def test_engines_endpoint_when_registry_missing(client, alice, monkeypatch):
    def missing():
        raise integrations.IntegrationUnavailable("app.ai.registry")

    monkeypatch.setattr(integrations, "list_engines", missing)
    data = client.get(f"{API}/engines", headers=alice).json()
    assert [e["available"] for e in data] == [False, False] and all(e["reason"] for e in data)


def test_generation_mcq_success(client, alice, setup, fake_engine):
    cid, doc_id = setup
    r = generate(client, alice, cid, [doc_id], "mcq", 3)
    assert r.status_code == 201, r.text
    gen = r.json()
    assert gen["status"] == "completed" and gen["item_count"] == 3 and gen["model"] == FAKE_MODEL
    assert len(gen["items"]) == 3
    item = gen["items"][0]
    assert item["type"] == "mcq" and item["id"] and item["position"] == 0
    assert item["correct_answer"] in item["options"]
    assert item["source"]["document_id"] == doc_id  # source réelle conservée par la validation
    # le moteur a reçu les passages (données non fiables) et les paramètres demandés
    req = fake_engine.calls[0]
    assert req.count == 3 and req.item_type.value == "mcq" and len(req.chunks) == 3

    lst = client.get(f"{API}/generations", headers=alice).json()
    assert lst["total"] == 1 and "items" not in lst["items"][0]
    detail = client.get(f"{API}/generations/{gen['id']}", headers=alice).json()
    assert detail["items"] == gen["items"]
    hidden = client.get(f"{API}/generations/{gen['id']}?hide_answers=true", headers=alice).json()
    assert "correct_answer" not in hidden["items"][0] and "explanation" not in hidden["items"][0]
    assert hidden["items"][0]["options"]


@pytest.mark.parametrize("item_type", ["true_false", "open", "flashcard", "summary"])
def test_generation_all_types(client, alice, setup, item_type):
    cid, doc_id = setup
    r = generate(client, alice, cid, [doc_id], item_type, 2)
    assert r.status_code == 201, r.text
    assert {i["type"] for i in r.json()["items"]} == {item_type}


def test_generation_input_validation(client, alice, setup):
    cid, doc_id = setup
    base = {"course_id": cid, "document_ids": [doc_id], "item_type": "mcq", "count": 3, "engine": "custom"}
    for patch in ({"count": 0}, {"count": 51}, {"engine": "gpt"}, {"item_type": "essay"}, {"document_ids": []},
                  {"document_ids": [doc_id, doc_id]}, {"language": "francais!"}, {"difficulty": "extreme"}):
        assert_error(client.post(f"{API}/generations", json={**base, **patch}, headers=alice), 422)


def test_generation_document_not_ready(client, alice, fake_engine, monkeypatch):
    monkeypatch.setattr(integrations, "process_file",
                        lambda *a: (_ for _ in ()).throw(RuntimeError("échec")))
    cid = make_course(client, alice)
    doc_id = upload(client, alice, cid).json()["id"]
    assert_error(generate(client, alice, cid, [doc_id]), 409, "document_not_ready")


def test_generation_engine_unavailable(client, alice, setup, monkeypatch):
    cid, doc_id = setup
    monkeypatch.setattr(integrations, "get_engine", lambda n: UnavailableEngine())
    body = assert_error(generate(client, alice, cid, [doc_id]), 409, "engine_unavailable")
    assert "checkpoint absent" in body["error"]["message"]
    assert client.get(f"{API}/generations", headers=alice).json()["total"] == 0


def test_generation_engine_error_is_recorded(client, alice, setup, monkeypatch):
    cid, doc_id = setup
    monkeypatch.setattr(integrations, "get_engine", lambda n: FailingEngine("timeout"))
    assert_error(generate(client, alice, cid, [doc_id]), 504, "timeout")
    monkeypatch.setattr(integrations, "get_engine", lambda n: FailingEngine("quota", "Quota atteint."))
    assert_error(generate(client, alice, cid, [doc_id]), 429, "quota")
    hist = client.get(f"{API}/generations?status=failed", headers=alice).json()
    assert hist["total"] == 2 and {g["error_code"] for g in hist["items"]} == {"timeout", "quota"}


def test_generation_invalid_output_rejected(client, alice, setup, monkeypatch):
    cid, doc_id = setup
    monkeypatch.setattr(integrations, "get_engine", lambda n: WrongTypeEngine())
    assert_error(generate(client, alice, cid, [doc_id], "mcq"), 502, "invalid_output")


def test_generation_crash_hides_internal_details(client, alice, setup, monkeypatch):
    cid, doc_id = setup
    monkeypatch.setattr(integrations, "get_engine", lambda n: CrashingEngine())
    body = assert_error(generate(client, alice, cid, [doc_id]), 502, "engine_error")
    assert "secret" not in body["error"]["message"]


def test_generation_isolation(client, alice, bob, setup):
    cid, doc_id = setup
    gen_id = generate(client, alice, cid, [doc_id]).json()["id"]
    bob_cid = make_course(client, bob)
    assert_error(generate(client, bob, cid, [doc_id]), 404)            # cours d'Alice
    assert_error(generate(client, bob, bob_cid, [doc_id]), 404)        # document d'Alice
    assert_error(client.get(f"{API}/generations/{gen_id}", headers=bob), 404)
    assert_error(client.get(f"{API}/generations/{gen_id}/export?format=json", headers=bob), 404)
    assert client.get(f"{API}/generations", headers=bob).json()["total"] == 0


def test_export_formats(client, alice, setup):
    cid, doc_id = setup
    gen_id = generate(client, alice, cid, [doc_id], "flashcard", 2).json()["id"]

    j = client.get(f"{API}/generations/{gen_id}/export?format=json", headers=alice)
    assert j.status_code == 200 and "attachment" in j.headers["content-disposition"]
    assert len(json.loads(j.text)["items"]) == 2

    c = client.get(f"{API}/generations/{gen_id}/export?format=csv", headers=alice)
    rows = list(csv.reader(io.StringIO(c.text.lstrip("﻿"))))
    assert rows[0][0] == "position" and len(rows) == 3
    assert rows[1][2].startswith("'=")  # injection de formule neutralisée

    a = client.get(f"{API}/generations/{gen_id}/export?format=anki", headers=alice)
    lines = a.text.strip().splitlines()
    assert lines[0] == "#separator:tab" and len([ln for ln in lines if not ln.startswith("#")]) == 2
    assert all(ln.count("\t") == 2 for ln in lines if not ln.startswith("#"))

    assert_error(client.get(f"{API}/generations/{gen_id}/export?format=xls", headers=alice), 422)
