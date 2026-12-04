"""Sélection de passages pour les longs documents.

`Retriever` est l'interface ; `Bm25Retriever` est l'implémentation par défaut (sans dépendance).
Un retriever à embeddings pourra l'implémenter plus tard sans changer `select_chunks`.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Protocol

from app.contracts.generation import ContextChunk

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_STOPWORDS = frozenset(
    "le la les un une des du de d l et en au aux ce ces cet cette que qui quoi dont ou est sont a ont "
    "par pour dans sur avec sans sous il elle ils elles on nous vous je tu se sa son ses leur leurs "
    "ne pas plus mais donc car ni si the of and to in is are was were an be by for on with as at "
    "it this that from or not".split()
)


def tokenize(text: str) -> list[str]:
    folded = unicodedata.normalize("NFD", text.lower())
    folded = "".join(c for c in folded if unicodedata.category(c) != "Mn")
    return [t for t in _TOKEN_RE.findall(folded) if len(t) > 1 and t not in _STOPWORDS]


class Retriever(Protocol):
    def select(self, chunks: list[ContextChunk], query: str | None, max_chars: int) -> list[ContextChunk]: ...


def _fit_first(chunk: ContextChunk, max_chars: int) -> ContextChunk:
    return chunk.model_copy(update={"text": chunk.text[:max_chars].rstrip() or chunk.text[:1]})


def spread_sample(chunks: list[ContextChunk], max_chars: int) -> list[ContextChunk]:
    """Échantillon régulier couvrant tout le document, dans le budget, ordre conservé."""
    n = len(chunks)
    avg = sum(len(c.text) for c in chunks) / n
    k = min(n, max(1, int(max_chars / max(avg, 1))))
    while k >= 1:
        if k == 1:
            idx = [0]
        else:
            idx = sorted({round(i * (n - 1) / (k - 1)) for i in range(k)})
        if sum(len(chunks[i].text) for i in idx) <= max_chars:
            return [chunks[i] for i in idx]
        k -= 1
    return [_fit_first(chunks[0], max_chars)]


class Bm25Retriever:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b

    def scores(self, chunks: list[ContextChunk], query: str) -> list[float]:
        q_terms = list(dict.fromkeys(tokenize(query)))
        docs = [Counter(tokenize(c.text)) for c in chunks]
        lengths = [sum(d.values()) for d in docs]
        n = len(chunks)
        avgdl = (sum(lengths) / n) or 1.0
        df = {t: sum(1 for d in docs if t in d) for t in q_terms}
        result: list[float] = []
        for d, dl in zip(docs, lengths):
            s = 0.0
            for t in q_terms:
                f = d.get(t, 0)
                if not f:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / avgdl))
            result.append(s)
        return result

    def select(self, chunks: list[ContextChunk], query: str | None, max_chars: int) -> list[ContextChunk]:
        if max_chars <= 0:
            raise ValueError("max_chars doit être > 0")
        if not chunks:
            return []
        if sum(len(c.text) for c in chunks) <= max_chars:
            return list(chunks)
        if not query or not tokenize(query):
            return spread_sample(chunks, max_chars)

        scores = self.scores(chunks, query)
        ranked = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: (-scores[i], i))
        if not ranked:  # aucune correspondance lexicale : couvrir le document plutôt que rien
            return spread_sample(chunks, max_chars)
        chosen: list[int] = []
        used = 0
        for i in ranked:
            size = len(chunks[i].text)
            if used + size <= max_chars:
                chosen.append(i)
                used += size
        if not chosen:
            return [_fit_first(chunks[ranked[0]], max_chars)]
        return [chunks[i] for i in sorted(chosen)]


_DEFAULT = Bm25Retriever()


def select_chunks(
    chunks: list[ContextChunk],
    query: str | None,
    max_chars: int,
    retriever: Retriever | None = None,
) -> list[ContextChunk]:
    """Sélectionne les passages à envoyer au moteur (budget `max_chars`, ordre du document conservé)."""
    return (retriever or _DEFAULT).select(chunks, query, max_chars)
