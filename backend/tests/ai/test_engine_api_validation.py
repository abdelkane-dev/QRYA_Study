import pytest

from app.ai.validation import validate_result
from app.contracts.generation import (
    EngineError,
    FlashcardItem,
    GenerationResult,
    ItemType,
    McqItem,
    SourceRef,
    TrueFalseItem,
)


def mcq(question="Quel organite produit l'énergie de la cellule ?", **kw) -> McqItem:
    base = dict(
        question=question,
        options=["La mitochondrie", "Le noyau", "Le ribosome", "Le lysosome"],
        correct_answer="La mitochondrie",
        explanation="La mitochondrie produit l'ATP.",
        source=SourceRef(document_id="d1", chunk_id="c1", page=1, quote="produit l'énergie de la cellule"),
    )
    base.update(kw)
    return McqItem(**base)


def result(items, **kw) -> GenerationResult:
    return GenerationResult(title="t", items=items, engine="api", model="m", **kw)


def test_valid_result_passes_unchanged(make_request):
    out = validate_result(result([mcq()]), make_request(count=1))
    assert len(out.items) == 1 and out.warnings == []
    assert out.items[0].source.chunk_id == "c1"


def test_fewer_items_than_count_warns(make_request):
    out = validate_result(result([mcq()]), make_request(count=3))
    assert any("1 élément(s) valide(s) sur 3" in w for w in out.warnings)


def test_extra_items_truncated(make_request):
    items = [mcq(question=q) for q in ("Quel est le rôle du noyau cellulaire ?", "Où se trouve l'ADN chez les eucaryotes ?", "Combien de membranes a la mitochondrie ?")]
    out = validate_result(result(items), make_request(count=2))
    assert len(out.items) == 2 and any("en trop" in w for w in out.warnings)


def test_duplicates_removed(make_request):
    a = mcq("Quel organite produit l'énergie de la cellule ?")
    b = mcq("Quel organite produit l'énergie de la cellule ?!")
    c = mcq("Quelle structure stocke l'information génétique ?")
    out = validate_result(result([a, b, c]), make_request(count=3))
    assert len(out.items) == 2
    assert any("doublon" in w for w in out.warnings)


def test_invented_chunk_and_document_removed(make_request):
    fake_chunk = mcq(source=SourceRef(document_id="d1", chunk_id="zzz"))
    fake_doc = mcq("Autre question sur le noyau cellulaire ?", source=SourceRef(document_id="inconnu", chunk_id="c9"))
    out = validate_result(result([fake_chunk, fake_doc]), make_request(count=2))
    assert out.items[0].source.chunk_id is None and out.items[0].source.document_id == "d1"
    assert out.items[1].source is None
    text = " ".join(out.warnings)
    assert "chunk_id inconnu" in text and "document_id inconnu" in text and "sans source" in text


def test_wrong_page_and_fake_quote_removed(make_request):
    item = mcq(source=SourceRef(document_id="d1", chunk_id="c1", page=99, quote="phrase totalement inventée"))
    out = validate_result(result([item]), make_request(count=1))
    src = out.items[0].source
    assert src.page is None and src.quote is None and src.chunk_id == "c1"
    assert any("page 99" in w for w in out.warnings) and any("citation introuvable" in w for w in out.warnings)


def test_require_sources_drops_unsourced(make_request):
    with pytest.raises(EngineError) as e:
        validate_result(result([mcq(source=None)]), make_request(count=1), require_sources=True)
    assert e.value.code == "invalid_output"


def test_true_false_contradiction_dropped(make_request):
    bad = TrueFalseItem(statement="Le noyau contient l'ADN.", correct_answer=True, explanation="Faux, le noyau ne contient rien.")
    good = TrueFalseItem(statement="La mitochondrie produit l'ATP.", correct_answer=True, explanation="Vrai, c'est son rôle.")
    out = validate_result(result([bad, good]), make_request(ItemType.true_false, 2))
    assert len(out.items) == 1 and out.items[0].statement.startswith("La mitochondrie")
    assert any("négation" in w for w in out.warnings)


def test_mcq_explanation_citing_only_wrong_option_dropped(make_request):
    bad = mcq(explanation="Le noyau est responsable de cette fonction.")
    good = mcq("Quelle structure contient l'ADN ?", options=["Le noyau", "Le ribosome", "Le lysosome"], correct_answer="Le noyau", explanation="Le noyau abrite l'ADN.")
    out = validate_result(result([bad, good]), make_request(count=2))
    assert len(out.items) == 1 and out.items[0].question.startswith("Quelle structure")


def test_wrong_type_dropped_and_empty_raises(make_request):
    card = FlashcardItem(front="Mitochondrie", back="Produit l'ATP", explanation="Cours p.1")
    with pytest.raises(EngineError) as e:
        validate_result(result([card]), make_request(ItemType.mcq, 1))
    assert e.value.code == "invalid_output"


def test_tampered_items_rejected_by_schema(make_request):
    item = McqItem.model_construct(  # contourne la validation : correct_answer hors options
        type="mcq", question="Question valide ici ?", options=["a1", "b2", "c3"], correct_answer="zzz",
        explanation="e", source=None, difficulty="medium",
    )
    with pytest.raises(EngineError) as e:
        validate_result(GenerationResult.model_construct(title="t", items=[item], engine="api", model="m", usage=None, warnings=[]), make_request(count=1))
    assert e.value.code == "invalid_output"


def test_input_result_not_mutated(make_request):
    res = result([mcq(source=SourceRef(document_id="d1", chunk_id="zzz"))])
    validate_result(res, make_request(count=1))
    assert res.items[0].source.chunk_id == "zzz"
