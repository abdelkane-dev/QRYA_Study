"""Erreurs du pipeline documentaire."""
from __future__ import annotations


class ExtractionError(Exception):
    """Échec d'extraction/traitement d'un document.

    `code` est stable et exploitable par l'API (ex. ``corrupt_file``, ``encrypted_file``,
    ``too_many_pages``, ``text_too_large``, ``no_text``, ``ocr_unavailable``,
    ``transcription_unavailable``, ``unsupported_format``). `message` est lisible par l'utilisateur.
    """

    def __init__(self, message: str, code: str = "extraction_error"):
        super().__init__(message)
        self.message = message
        self.code = code

    def __repr__(self) -> str:  # pragma: no cover - confort de debug
        return f"ExtractionError(code={self.code!r}, message={self.message!r})"
