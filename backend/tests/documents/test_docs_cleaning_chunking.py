from app.documents.chunking import chunk_document, chunk_text
from app.documents.cleaning import clean_document, clean_text, normalize_text
from app.documents.extraction.base import ExtractedDocument, ExtractedPage


def test_normalize_unicode_and_control_chars():
    assert normalize_text("ﬁnance ok​\x07") == "finance ok"
    assert normalize_text("a­b") == "ab"


def test_hyphenation_and_reflow():
    out = clean_text("La respira-\ntion cellu-\nlaire est essentielle\npour la vie.\n\nNouveau paragraphe.")
    assert "respiration cellulaire est essentielle pour la vie." in out
    assert out.split("\n\n")[1] == "Nouveau paragraphe."


def test_multiple_spaces_and_paragraphs_kept():
    out = clean_text("a    b   c\n\n\n\nsecond   paragraphe")
    assert out == "a b c\n\nsecond paragraphe"


def test_list_items_keep_their_lines():
    out = clean_text("Étapes :\n- première\n- deuxième\n- troisième")
    assert out.splitlines() == ["Étapes :", "- première", "- deuxième", "- troisième"]


def test_repeated_headers_footers_and_page_numbers_removed():
    pages = [
        ExtractedPage(
            i,
            "Cours de Biologie - UIE\n"
            f"Contenu unique {w} sur les enzymes.\nLigne {w} sur les substrats.\n"
            f"Ligne {w} sur les produits.\nLigne {w} sur la cinétique.\nPage {i}\n",
        )
        for i, w in enumerate(["alpha", "beta", "gamma", "delta", "epsilon"], start=1)
    ]
    cleaned = clean_document(ExtractedDocument(pages=pages))
    for p in cleaned.pages:
        assert "Cours de Biologie" not in p.text
        assert "Page" not in p.text
        assert "Contenu unique" in p.text and "Ligne" in p.text
    assert [p.page for p in cleaned.pages] == [1, 2, 3, 4, 5]


def test_isolated_page_number_removed_but_inline_numbers_kept():
    pages = [ExtractedPage(1, "Texte A en 1998 puis 2004.\n\n12"), ExtractedPage(2, "Suite du texte.\n- 13 -")]
    cleaned = clean_document(ExtractedDocument(pages=pages))
    assert cleaned.pages[0].text == "Texte A en 1998 puis 2004."
    assert cleaned.pages[1].text == "Suite du texte."


def test_empty_pages_dropped_and_metadata_kept():
    doc = ExtractedDocument(pages=[ExtractedPage(1, "  \n "), ExtractedPage(2, "Utile")], metadata={"k": 1})
    out = clean_document(doc)
    assert [p.page for p in out.pages] == [2]
    assert out.metadata == {"k": 1}


# ---------- chunking ----------

SENT = "Cette phrase explique un concept important du cours. "


def test_chunks_respect_size_and_cover_text():
    text = SENT * 60
    chunks = chunk_text(text, 800, 100)
    assert len(chunks) > 3
    assert all(len(c) <= 800 for c in chunks)
    # tout le contenu est présent (comparaison sur les mots)
    assert set(" ".join(chunks).split()) == set(text.split())


def test_chunks_cut_at_sentence_boundaries():
    chunks = chunk_text(SENT * 60, 800, 100)
    assert all(c.rstrip().endswith(".") for c in chunks)


def test_chunks_overlap():
    texts = [f"Phrase numéro {i} avec quelques mots utiles pour remplir. " for i in range(80)]
    chunks = chunk_text("".join(texts), 400, 100)
    assert len(chunks) > 2
    for a, b in zip(chunks, chunks[1:]):
        shared = set(a.split()[-8:]) & set(b.split()[:12])
        assert shared, "recouvrement attendu entre chunks consécutifs"


def test_no_overlap_option_and_paragraphs():
    chunks = chunk_text("Para un.\n\nPara deux.", 100, 0)
    assert chunks == ["Para un.\n\nPara deux."]


def test_giant_sentence_hard_split():
    chunks = chunk_text("mot " * 1000, 300, 50)
    assert all(len(c) <= 300 for c in chunks)
    assert len(chunks) >= 13


def test_empty_text_gives_no_chunks():
    assert chunk_text("   ", 800, 100) == []


def test_chunk_document_keeps_page_section_and_index():
    doc = ExtractedDocument(
        pages=[
            ExtractedPage(1, SENT * 30, "Intro"),
            ExtractedPage(2, "Court.", "Suite"),
            ExtractedPage(None, SENT * 2, None),
        ]
    )
    chunks = chunk_document(doc)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert {c.page for c in chunks} == {1, 2, None}
    assert all(c.section == "Intro" for c in chunks if c.page == 1)
    assert [c for c in chunks if c.page == 2][0].text == "Court."


def test_invalid_params():
    import pytest

    with pytest.raises(ValueError):
        chunk_text("x" * 100, 10, 0)
    with pytest.raises(ValueError):
        chunk_text("x" * 100, 200, 150)
