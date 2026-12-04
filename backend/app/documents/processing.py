"""Point d'entrée UNIQUE du pipeline documentaire : extraction -> nettoyage -> découpage."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .chunking import DEFAULT_CHUNK_SIZE, DEFAULT_OVERLAP, ChunkData, chunk_document
from .cleaning import clean_document
from .errors import ExtractionError
from .extraction import extract
from .extraction.base import ExtractionLimits
from .ocr import OcrEngine

logger = logging.getLogger(__name__)


@dataclass
class ProcessedDocument:
    chunks: list[ChunkData]
    page_count: int | None
    warnings: list[str] = field(default_factory=list)


def process_file(
    path: Path,
    extension: str,
    document_id: str,
    *,
    max_pages: int = ExtractionLimits.max_pages,
    max_text_chars: int = ExtractionLimits.max_text_chars,
    max_file_bytes: int = ExtractionLimits.max_file_bytes,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
    ocr: OcrEngine | None = None,
) -> ProcessedDocument:
    """Traite un fichier stocké. Lève ``ExtractionError`` (code stable) en cas d'échec.

    Aucune exception autre que ExtractionError ne sort de cette fonction.
    `page_count` : nombre de pages/diapos (PDF, PPTX) ou None (TXT, DOCX).
    """
    path = Path(path)
    limits = ExtractionLimits(max_file_bytes=max_file_bytes, max_pages=max_pages, max_text_chars=max_text_chars)
    try:
        if not path.is_file():
            raise ExtractionError("Fichier introuvable.", "file_not_found")
        size = path.stat().st_size
        if size == 0:
            raise ExtractionError("Fichier vide.", "empty_file")
        if size > max_file_bytes:
            raise ExtractionError(
                f"Fichier trop volumineux ({size} octets, maximum {max_file_bytes}).", "file_too_large"
            )

        extracted = extract(path, extension, limits, ocr)
        warnings = list(extracted.warnings)
        page_count = extracted.metadata.get("page_count")

        cleaned = clean_document(extracted)
        chunks = chunk_document(cleaned, chunk_size, overlap)
        if not chunks:
            hint = " (document probablement scanné : OCR requis)" if extracted.metadata.get("scanned_pages") else ""
            raise ExtractionError(f"Aucun texte exploitable dans le document{hint}.", "no_text")
        return ProcessedDocument(chunks=chunks, page_count=page_count, warnings=warnings)
    except ExtractionError:
        raise
    except Exception as exc:  # filet de sécurité : jamais de trace brute vers l'API
        logger.exception("Erreur inattendue au traitement du document %s", document_id)
        raise ExtractionError("Erreur inattendue pendant le traitement du document.", "processing_error") from exc
