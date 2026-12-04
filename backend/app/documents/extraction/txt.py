"""Extraction TXT avec détection d'encodage robuste."""
from __future__ import annotations

from pathlib import Path

from ..errors import ExtractionError
from ..ocr import OcrEngine
from .base import ExtractedDocument, ExtractedPage, ExtractionLimits


def decode_bytes(raw: bytes) -> tuple[str, str]:
    """Décode des octets en texte. Retourne (texte, encodage)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), "utf-16"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(raw).best()
        if best is not None and best.encoding:
            return str(best), best.encoding
    except Exception:
        pass
    try:
        return raw.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def extract_txt(path: Path, limits: ExtractionLimits, ocr: OcrEngine | None = None) -> ExtractedDocument:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ExtractionError("Fichier texte illisible.", "corrupt_file") from exc
    if b"\x00" in raw[:8192] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ExtractionError("Le fichier n'est pas un texte (contenu binaire).", "corrupt_file")
    text, encoding = decode_bytes(raw)
    if len(text) > limits.max_text_chars:
        raise ExtractionError(
            f"Texte trop volumineux (plus de {limits.max_text_chars} caractères).", "text_too_large"
        )
    doc = ExtractedDocument(
        pages=[ExtractedPage(page=None, text=text)],
        metadata={"format": "txt", "encoding": encoding},
    )
    if "�" in text:
        doc.add_warning("Certains caractères n'ont pas pu être décodés (encodage incertain).")
    return doc
