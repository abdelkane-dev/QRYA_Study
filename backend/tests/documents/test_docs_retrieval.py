import pytest

from app.contracts.generation import ContextChunk
from app.documents.retrieval import Bm25Retriever, select_chunks, tokenize


def make_chunks(n: int, size: int = 200, special: dict[int, str] | None = None) -> list[ContextChunk]:
    out = []
    for i in range(n):
        body = (special or {}).get(i, f"Passage generique numero {i} sur divers sujets. ")
        text = (body + " x" * size)[:size]
        out.append(ContextChunk(chunk_id=f"c{i}", document_id="d1", page=i + 1, text=text))
    return out


def test_tokenize_folds_accents_and_stopwords():
    assert tokenize("Les Mitochondries, de la cellule!") == ["mitochondries", "cellule"]
    assert tokenize("été") == ["ete"]


def test_everything_returned_when_it_fits():
    chunks = make_chunks(5)
    assert select_chunks(chunks, "q", 10_000) == chunks
    assert select_chunks([], "q", 100) == []


def test_bm25_selects_relevant_in_document_order():
    chunks = make_chunks(
        40,
        special={
            30: "La photosynthese produit du glucose grace a la chlorophylle",
            5: "La chlorophylle absorbe la lumiere pendant la photosynthese",
        },
    )
    out = select_chunks(chunks, "photosynthèse chlorophylle", 450)
    ids = [c.chunk_id for c in out]
    assert ids == ["c5", "c30"]  # pertinents, ordre du document
    assert sum(len(c.text) for c in out) <= 450


def test_budget_always_respected_with_query():
    chunks = make_chunks(50, special={i: "enzyme enzyme substrat" for i in range(0, 50, 2)})
    out = select_chunks(chunks, "enzyme", 1000)
    assert sum(len(c.text) for c in out) <= 1000
    assert [c.chunk_id for c in out] == sorted((c.chunk_id for c in out), key=lambda s: int(s[1:]))


def test_no_query_spreads_over_whole_document():
    chunks = make_chunks(100)
    out = select_chunks(chunks, None, 2000)
    idx = [int(c.chunk_id[1:]) for c in out]
    assert sum(len(c.text) for c in out) <= 2000
    assert idx == sorted(idx)
    assert idx[0] == 0 and idx[-1] == 99  # couvre début et fin
    gaps = [b - a for a, b in zip(idx, idx[1:])]
    assert max(gaps) - min(gaps) <= 1  # répartition régulière


def test_blank_query_and_no_match_fall_back_to_spread():
    chunks = make_chunks(30)
    spread = select_chunks(chunks, None, 1000)
    assert select_chunks(chunks, "   ", 1000) == spread
    nomatch = select_chunks(chunks, "zzzzqqq", 1000)
    assert nomatch == spread


def test_oversized_single_chunk_truncated_not_dropped():
    chunks = make_chunks(3, size=500)
    out = select_chunks(chunks, None, 100)
    assert len(out) == 1 and len(out[0].text) <= 100
    assert chunks[0].text != out[0].text  # l'original n'est pas modifié
    assert len(chunks[0].text) == 500


def test_invalid_budget():
    with pytest.raises(ValueError):
        select_chunks(make_chunks(2), "q", 0)


def test_custom_retriever_can_be_plugged():
    class First:
        def select(self, chunks, query, max_chars):
            return chunks[:1]

    chunks = make_chunks(5)
    assert select_chunks(chunks, "q", 10, retriever=First()) == chunks[:1]


def test_bm25_prefers_rarer_terms():
    chunks = make_chunks(
        10, special={1: "commun commun commun", 2: "commun rareterme"}
    )
    scores = Bm25Retriever().scores(chunks, "commun rareterme")
    assert scores[2] > scores[1]
