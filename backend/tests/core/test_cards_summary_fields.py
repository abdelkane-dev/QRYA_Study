"""Flashcards (indice, type) et résumés (termes clés) : champs facultatifs, rétro-compatibles et tolérants."""
from app.ai.api_engine.parsing import parse_items
from app.contracts.generation import ContextChunk, Difficulty, FlashcardItem, GenerationRequest, ItemType, SummaryItem


def _req(t):
    return GenerationRequest(item_type=t, count=1, difficulty=Difficulty.medium,
                             chunks=[ContextChunk(chunk_id="c1", document_id="d1", text="texte du cours")])


SRC = '"source":{"document_id":"d1","chunk_id":"c1"}'


def test_anciennes_cartes_et_resumes_restent_valides():
    f = FlashcardItem(front="Qu'est-ce qu'un token ?", back="Une unité de texte.", explanation="x")
    assert f.hint is None and f.kind is None
    s = SummaryItem(heading="Titre", content="Contenu", explanation="x")
    assert s.key_terms == []


def test_parsing_flashcard_garde_hint_et_kind_valides():
    raw = f'{{"title":"t","items":[{{"front":"Différence entre A et B ?","back":"A fait x, B fait y.","kind":"difference","hint":" deux notions voisines ","explanation":"x",{SRC}}}]}}'
    _, items, _ = parse_items(raw, _req(ItemType.flashcard))
    assert items[0].kind == "difference" and items[0].hint == "deux notions voisines"


def test_parsing_flashcard_retire_champs_invalides_sans_perdre_la_carte():
    raw = f'{{"title":"t","items":[{{"front":"Qu\'est-ce que X ?","back":"Y.","kind":"inconnu","hint":123,"explanation":"x",{SRC}}}]}}'
    _, items, _ = parse_items(raw, _req(ItemType.flashcard))
    assert len(items) == 1 and items[0].kind is None and items[0].hint is None


def test_parsing_resume_termes_cles_nettoyes():
    raw = (f'{{"title":"t","items":[{{"heading":"Attention","content":"Elle pondère le contexte.","bullet_points":["a"],'
           f'"key_terms":[{{"term":"Token","definition":"Unité de texte."}},{{"term":"","definition":"vide"}},"bizarre"],'
           f'"explanation":"x",{SRC}}}]}}')
    _, items, _ = parse_items(raw, _req(ItemType.summary))
    assert [t.term for t in items[0].key_terms] == ["Token"]
