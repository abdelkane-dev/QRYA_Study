from qrya_gpt.tokenizer import SPECIAL_TOKENS, BPETokenizer

TEXTS = [
    "La photosynthèse est le processus par lequel les plantes fabriquent de la matière organique.",
    "L'écart-type est la racine carrée de la variance. Élève, garçon, où, déjà !",
    "Le Mali est devenu indépendant le 22 septembre 1960.",
] * 5


def _tok(vocab=400):
    return BPETokenizer.train(TEXTS, vocab_size=vocab)


def test_roundtrip_french_and_unseen_chars():
    tok = _tok()
    for s in TEXTS + ["Texte jamais vu : ½ ∑ 🚀 — « guillemets »\n\ttab", ""]:
        assert tok.decode(tok.encode(s)) == s


def test_bpe_learns_merges_and_compresses():
    tok = _tok()
    assert len(tok.merges) > 0
    s = TEXTS[0]
    assert len(tok.encode(s)) < len(s.encode("utf-8"))  # moins de jetons que d'octets
    assert tok.vocab_size == len(SPECIAL_TOKENS) + 256 + len(tok.merges)


def test_special_tokens_single_id_only_when_allowed():
    tok = _tok()
    s = "<q> question <ans> réponse"
    ids_allowed = tok.encode(s, allow_special=True)
    assert tok.special_id("<q>") in ids_allowed and tok.special_id("<ans>") in ids_allowed
    ids_plain = tok.encode(s)  # défaut : texte non fiable -> pas de jeton spécial
    assert all(i >= tok.n_special for i in ids_plain)
    assert tok.decode(ids_plain) == s


def test_save_load_json(tmp_path):
    tok = _tok()
    p = tmp_path / "tok.json"
    tok.save(p)
    tok2 = BPETokenizer.load(p)
    assert tok2.merges == tok.merges and tok2.special_tokens == tok.special_tokens
    for s in TEXTS:
        assert tok2.encode(s) == tok.encode(s)
