"""Découpe en segments cohérents (~800 caractères, recouvrement ~100, coupes aux phrases)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .extraction.base import ExtractedDocument

DEFAULT_CHUNK_SIZE = 800
DEFAULT_OVERLAP = 100

_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÀ-ÖØ-Þ0-9«\"(])|\n")


@dataclass(frozen=True)
class ChunkData:
    index: int
    text: str
    page: int | None = None
    section: str | None = None


def _hard_split(text: str, size: int) -> list[str]:
    """Coupe un texte sans ponctuation en morceaux <= size, aux espaces si possible."""
    parts: list[str] = []
    while len(text) > size:
        cut = text.rfind(" ", 0, size)
        if cut < size // 2:
            cut = size
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


def _units(text: str, size: int) -> list[tuple[str, bool]]:
    """Unités atomiques (phrases) <= size ; le booléen indique un début de paragraphe."""
    units: list[tuple[str, bool]] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        pieces = [paragraph] if len(paragraph) <= size else [
            p for sentence in _SENTENCE_RE.split(paragraph) if sentence.strip()
            for p in (_hard_split(sentence.strip(), size) if len(sentence.strip()) > size else [sentence.strip()])
        ]
        for i, piece in enumerate(pieces):
            units.append((piece, i == 0))
    return units


def _tail(text: str, overlap: int) -> str:
    """Fin de texte (~overlap caractères) démarrant à une frontière de mot."""
    if overlap <= 0:
        return ""
    if len(text) <= overlap:
        return text
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1:] if space >= 0 else tail


def chunk_text(text: str, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = DEFAULT_OVERLAP) -> list[str]:
    if chunk_size < 50:
        raise ValueError("chunk_size trop petit (minimum 50)")
    if not 0 <= overlap < chunk_size // 2:
        raise ValueError("overlap doit être compris entre 0 et chunk_size/2")
    chunks: list[str] = []
    current = ""
    fresh = False  # `current` contient du contenu nouveau (pas seulement le recouvrement)
    for unit, new_par in _units(text, chunk_size):
        sep = "\n\n" if new_par else " "
        if current and len(current) + len(sep) + len(unit) > chunk_size:
            if fresh:
                chunks.append(current)
            tail = _tail(current, overlap)
            current = tail if tail and len(tail) + 1 + len(unit) <= chunk_size else ""
            fresh = False
            sep = " "
        current = f"{current}{sep}{unit}" if current else unit
        fresh = True
    if current and fresh:
        chunks.append(current)
    return chunks


def chunk_document(
    doc: ExtractedDocument,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[ChunkData]:
    """Découpe chaque page/section séparément pour conserver `page` et `section`."""
    result: list[ChunkData] = []
    for page in doc.pages:
        for piece in chunk_text(page.text, chunk_size, overlap):
            piece = piece.strip()
            if piece:
                result.append(ChunkData(index=len(result), text=piece, page=page.page, section=page.section))
    return result
