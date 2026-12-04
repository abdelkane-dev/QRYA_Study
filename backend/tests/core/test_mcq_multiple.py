"""QCM à réponses multiples + vrai/faux avec mise en situation : contrat, parsing, notation."""
import pytest
from pydantic import ValidationError

from app.ai.api_engine.parsing import parse_items
from app.contracts.generation import (
    ContextChunk, Difficulty, GenerationRequest, ItemType, McqItem, TrueFalseItem,
)
from app.schemas.quiz import AnswerIn
from app.services.quiz_service import grade_item

OPTS = ["Encodeur", "Décodeur", "Pixel", "Attention", "Bruit"]


def _mcq(**kw):
    base = dict(question="Quelles sont des composantes d'un Transformer ?", options=OPTS, explanation="Parce que.")
    return McqItem(**{**base, **kw})


def test_ancien_format_une_seule_reponse_reste_valide():
    it = McqItem(question="Que prédit un LLM ?", options=["Token", "Image", "Son"], correct_answer="Token", explanation="x")
    assert it.correct_answers == ["Token"] and it.multiple is False


def test_multi_calcule_multiple_et_premiere_reponse():
    it = _mcq(correct_answers=["Encodeur", "Attention"])
    assert it.multiple is True and it.correct_answer == "Encodeur"


def test_refuse_reponse_hors_options_doublons_ou_toutes_correctes():
    with pytest.raises(ValidationError):
        _mcq(correct_answers=["Encodeur", "Inconnue"])
    with pytest.raises(ValidationError):
        _mcq(correct_answers=["Encodeur", "encodeur"])
    with pytest.raises(ValidationError):
        _mcq(correct_answers=OPTS)
    with pytest.raises(ValidationError):
        _mcq()  # aucune bonne réponse


def test_notation_tout_ou_rien():
    it = _mcq(correct_answers=["Encodeur", "Attention"])
    ok = grade_item(it, AnswerIn(question_id="q", answer=["attention", "Encodeur"]))
    assert ok[0] == "correct"
    partiel = grade_item(it, AnswerIn(question_id="q", answer=["Encodeur"]))
    assert partiel[0] == "incorrect"
    trop = grade_item(it, AnswerIn(question_id="q", answer=["Encodeur", "Attention", "Bruit"]))
    assert trop[0] == "incorrect"
    assert grade_item(it, None)[0] == "unanswered"
    assert grade_item(it, AnswerIn(question_id="q", answer=[]))[0] == "unanswered"


def test_notation_qcm_simple_accepte_liste_a_un_element():
    it = _mcq(correct_answers=["Encodeur"])
    assert grade_item(it, AnswerIn(question_id="q", answer=["Encodeur"]))[0] == "correct"
    assert grade_item(it, AnswerIn(question_id="q", answer="Encodeur"))[0] == "correct"


def test_parsing_lettres_et_champ_multiple_non_fiable():
    req = GenerationRequest(item_type=ItemType.mcq, count=1, difficulty=Difficulty.medium,
                            chunks=[ContextChunk(chunk_id="c1", document_id="d1", text="texte")])
    raw = ('{"title":"t","items":[{"question":"Quelles composantes ?","options":["Encodeur","Décodeur","Pixel","Bruit"],'
           '"correct_answers":["A","B"],"multiple":false,"explanation":"x",'
           '"source":{"document_id":"d1","chunk_id":"c1"}}]}')
    _, items, _ = parse_items(raw, req)
    assert items[0].correct_answers == ["Encodeur", "Décodeur"] and items[0].multiple is True


def test_vrai_faux_contexte_facultatif():
    assert TrueFalseItem(statement="Un LLM prédit le token suivant.", correct_answer=True, explanation="x").context is None
    tf = TrueFalseItem(context="Une étudiante entraîne un modèle.", statement="Le fine-tuning adapte un modèle.",
                       correct_answer=True, explanation="x")
    assert tf.context.startswith("Une étudiante")
