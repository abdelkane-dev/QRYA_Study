import json

import pytest

from app.ai.api_engine.parsing import build_result, estimate_cost, extract_json, parse_items
from app.contracts.generation import EngineError, ItemType

from helpers_ai import mcq_json


def test_extract_plain_json():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_from_code_fence_with_text_around():
    text = 'Voici le résultat :\n```json\n{"items": [1, 2]}\n```\nBonne révision !'
    assert extract_json(text) == {"items": [1, 2]}


def test_extract_json_after_prose_without_fence():
    assert extract_json('Bien sûr. {"x": {"y": 2}} fin') == {"x": {"y": 2}}


@pytest.mark.parametrize("text", ['{"items": [{"a": 1}, {"b"', "", "   ", "pas de json ici"])
def test_partial_or_missing_json_is_clear_error(text):
    with pytest.raises(EngineError) as e:
        extract_json(text)
    assert e.value.code == "invalid_output"


def test_parse_mcq_ok(make_request):
    req = make_request(ItemType.mcq, 2)
    title, items, warns = parse_items(mcq_json(2), req)
    assert title == "Biologie cellulaire" and len(items) == 2 and warns == []
    assert items[0].type == "mcq"


def test_build_result_sets_engine_and_model(make_request):
    from app.contracts.generation import UsageInfo

    res = build_result(mcq_json(1), make_request(count=1), "mon-modele", UsageInfo(prompt_tokens=10))
    assert res.engine == "api" and res.model == "mon-modele" and res.usage.prompt_tokens == 10


def test_mcq_letter_answer_is_mapped(make_request):
    data = json.loads(mcq_json(1))
    data["items"][0]["correct_answer"] = "A"
    _, items, _ = parse_items(json.dumps(data), make_request(count=1))
    assert items[0].correct_answer == "La mitochondrie"


def test_true_false_french_boolean(make_request):
    payload = {"items": [{"statement": "Le noyau contient l'ADN.", "correct_answer": "Vrai", "explanation": "Oui, d'après le cours."}]}
    _, items, _ = parse_items(json.dumps(payload), make_request(ItemType.true_false, 1))
    assert items[0].correct_answer is True


def test_invalid_items_dropped_with_warning_but_valid_kept(make_request):
    data = json.loads(mcq_json(2))
    data["items"][0]["correct_answer"] = "Réponse hors options"
    _, items, warns = parse_items(json.dumps(data), make_request(count=2))
    assert len(items) == 1
    assert len(warns) == 1 and "ignoré" in warns[0]


def test_all_items_invalid_raises(make_request):
    payload = {"items": [{"question": "x"}, "pas un objet"]}
    with pytest.raises(EngineError) as e:
        parse_items(json.dumps(payload), make_request())
    assert e.value.code == "invalid_output"


def test_missing_items_key_raises(make_request):
    with pytest.raises(EngineError):
        parse_items('{"title": "x"}', make_request())


def test_source_document_id_derived_from_known_chunk(make_request):
    data = json.loads(mcq_json(1))
    del data["items"][0]["source"]["document_id"]
    _, items, _ = parse_items(json.dumps(data), make_request(count=1))
    assert items[0].source.document_id == "d1"


def test_type_is_forced_to_requested_type(make_request):
    data = json.loads(mcq_json(1))
    data["items"][0]["type"] = "flashcard"  # le modèle se trompe de type
    _, items, _ = parse_items(json.dumps(data), make_request(count=1))
    assert items[0].type == "mcq"


def test_cost_estimate_only_when_known():
    assert estimate_cost(1000, 500, None, None) is None
    assert estimate_cost(None, 5, 1.0, 2.0) is None
    assert estimate_cost(1_000_000, 1_000_000, 3.0, 15.0) == 18.0
