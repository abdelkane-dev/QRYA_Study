import pytest
import torch

from qrya_gpt.config import get_config
from qrya_gpt.dataset import build_examples, extract_definition, load_corpus, make_question, split_sections
from qrya_gpt.formats import FormatError, parse_fields, split_fields, target_ids
from qrya_gpt.generate import GenConfig, filter_logits, generate_constrained, generate_free
from qrya_gpt.model import GPTModel
from qrya_gpt.tokenizer import BPETokenizer

from conftest import ML_DIR

MCQ = [("<q>", "Qu'est-ce que la médiane ?"), ("<opt>", "A"), ("<opt>", "B"), ("<opt>", "C"),
       ("<ans>", "B"), ("<exp>", "Le texte dit : ...")]


def test_parse_and_roundtrip_through_ids():
    tok = BPETokenizer.train(["médiane valeur texte"] * 3, vocab_size=300)
    item = parse_fields("mcq", MCQ)
    assert item["options"] == ["A", "B", "C"] and item["correct_answer"] == "B"
    fields = split_fields(tok, target_ids(tok, MCQ))
    assert parse_fields("mcq", fields) == item


@pytest.mark.parametrize("fields", [
    MCQ[:1] + MCQ[2:],                       # seulement 2 options
    [("<q>", "x")] + MCQ[1:4] + [("<ans>", "Z"), ("<exp>", "e")],  # réponse hors options
    MCQ[:-1],                                # explication manquante
])
def test_invalid_outputs_rejected(fields):
    with pytest.raises(FormatError):
        parse_fields("mcq", fields)


def test_true_false_parsing():
    assert parse_fields("true_false", [("<stmt>", "Le ciel est bleu."), ("<ans>", "faux"),
                                       ("<exp>", "e")])["correct_answer"] is False


def test_definition_extraction_and_question():
    d = extract_definition("L'écart-type est la racine carrée de la variance.")
    assert d and d.subj == "L'écart-type" and d.verb == "est"
    assert make_question(d) == "Qu'est-ce que l'écart-type ?"
    assert extract_definition("Le modèle est entraîné sur des données.") is None  # passif refusé


def test_dataset_split_is_by_section_and_reproducible():
    secs = load_corpus(ML_DIR / "data" / "corpus")
    tr1, va1 = split_sections(secs, 0.15, 42)
    tr2, va2 = split_sections(secs, 0.15, 42)
    assert [s.title for s in va1] == [s.title for s in va2]
    assert not {s.title for s in tr1} & {s.title for s in va1}
    exs = build_examples(va1, seed=1, windows_per_def=1)
    for ex in exs:
        parse_fields(ex.task, ex.fields)  # tous les exemples respectent la grammaire


def test_filter_logits_top_k_top_p():
    logits = torch.tensor([4.0, 3.0, 2.0, 1.0, 0.0])
    k = filter_logits(logits, top_k=2)
    assert torch.isinf(k[2:]).all() and not torch.isinf(k[:2]).any()
    p = filter_logits(logits, top_p=0.5)
    assert not torch.isinf(p[0]) and torch.isinf(p[-1])


def test_generation_untrained_model_runs_and_is_judged():
    """Un modèle non entraîné produit du bruit : le décodage doit le signaler, pas l'inventer."""
    tok = BPETokenizer.train(["la médiane est une valeur"] * 3, vocab_size=300)
    torch.manual_seed(0)
    m = GPTModel(get_config("test", vocab_size=tok.vocab_size, context_length=64))
    cfg = GenConfig(max_new_tokens=30, max_field_tokens=4)
    g = torch.Generator().manual_seed(0)
    free = generate_free(m, tok, "mcq", "La médiane est une valeur.", cfg, g)
    assert free.item is None or isinstance(free.item, dict)
    con = generate_constrained(m, tok, "flashcard", "La médiane est une valeur.", cfg, g)
    assert con.raw_text.startswith("<front>")
    assert con.new_tokens <= cfg.max_new_tokens + 1
