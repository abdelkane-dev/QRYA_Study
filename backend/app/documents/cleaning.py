"""Nettoyage du texte extrait : normalisation, artefacts de mise en page, paragraphes conservés."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .extraction.base import ExtractedDocument, ExtractedPage

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​‌‍⁠﻿]")
_SOFT_HYPHEN = "­"
_PAGE_NUMBER_RE = re.compile(
    r"^\s*[-–—\[(]?\s*(?:page|p\.|diapo|slide)?\s*\d{1,4}\s*(?:/|sur|of)?\s*(?:\d{1,4})?\s*[-–—\])]?\s*$",
    re.IGNORECASE,
)
_HYPHEN_BREAK_RE = re.compile(r"(?<=[^\W\d_])-\n[ \t]*(?=[a-zà-öø-ÿ])")
_LIST_START_RE = re.compile(r"^\s*(?:[-•*·▪●◦–]|\d{1,3}[.)]|[a-z][.)])\s+")
_SENTENCE_END = (".", "!", "?", ":", ";", "…")
_EDGE_LINES = 2  # lignes examinées en haut/bas de chaque page pour en-têtes/pieds
_MIN_LINES_FOR_HEADERS = 5  # en dessous, la page est trop courte : on ne retire pas de lignes répétées


def normalize_text(text: str) -> str:
    """Unicode NFKC, retrait des caractères de contrôle et des césures conditionnelles."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(_SOFT_HYPHEN + "\n", "").replace(_SOFT_HYPHEN, "")
    text = text.replace(" ", " ").replace("\t", " ")
    return _CONTROL_RE.sub("", text)


def _signature(line: str) -> str:
    """Forme comparable d'une ligne (chiffres masqués) pour détecter en-têtes/pieds répétés."""
    return re.sub(r"\d+", "#", line.strip().lower())


def _is_page_number(line: str) -> bool:
    return bool(_PAGE_NUMBER_RE.match(line)) and any(c.isdigit() for c in line)


def _strip_headers_footers(pages: list[ExtractedPage]) -> None:
    """Retire les lignes répétées en haut/bas de page et les numéros de page isolés (en place)."""
    paged = [p for p in pages if p.page is not None]
    split = {id(p): p.text.split("\n") for p in paged}

    counts: Counter[str] = Counter()
    if len(paged) >= 3:
        for p in paged:
            lines = [ln for ln in split[id(p)] if ln.strip()]
            if len(lines) < _MIN_LINES_FOR_HEADERS:
                continue
            edge = lines[:_EDGE_LINES] + lines[-_EDGE_LINES:]
            for sig in {_signature(ln) for ln in edge}:
                counts[sig] += 1
    threshold = max(3, int(len(paged) * 0.5 + 0.5))
    repeated = {sig for sig, n in counts.items() if n >= threshold and len(sig) > 1}

    for p in paged:
        lines = split[id(p)]
        non_empty = [i for i, ln in enumerate(lines) if ln.strip()]
        edge_idx = set(non_empty[:_EDGE_LINES] + non_empty[-_EDGE_LINES:])
        long_enough = len(non_empty) >= _MIN_LINES_FOR_HEADERS
        keep: list[str] = []
        for i, ln in enumerate(lines):
            if i in edge_idx and ln.strip():
                if _is_page_number(ln) or (long_enough and _signature(ln) in repeated):
                    continue
            keep.append(ln)
        p.text = "\n".join(keep)


def _reflow(text: str) -> str:
    """Recolle les lignes coupées par la mise en page, en gardant paragraphes et listes."""
    text = _HYPHEN_BREAK_RE.sub("", text)
    out_paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        result = lines[0]
        for prev, cur in zip(lines, lines[1:]):
            keep_break = bool(_LIST_START_RE.match(cur)) or (
                prev.endswith(_SENTENCE_END) and len(prev) < 60
            )
            result += ("\n" if keep_break else " ") + cur
        out_paragraphs.append(result)
    return "\n\n".join(out_paragraphs)


def clean_text(text: str) -> str:
    """Nettoie un texte isolé (sans logique multi-pages)."""
    text = normalize_text(text)
    text = _reflow(text)
    text = re.sub(r"[ ]{2,}", " ", text)
    text = re.sub(r"[ ]+\n", "\n", text)
    return text.strip()


def clean_document(doc: ExtractedDocument) -> ExtractedDocument:
    """Nettoie un document extrait. Les pages devenues vides sont retirées."""
    pages = [ExtractedPage(p.page, normalize_text(p.text), p.section) for p in doc.pages]
    _strip_headers_footers(pages)
    cleaned: list[ExtractedPage] = []
    for p in pages:
        text = clean_text(p.text)
        if text:
            cleaned.append(ExtractedPage(p.page, text, p.section))
    return ExtractedDocument(pages=cleaned, metadata=dict(doc.metadata))
