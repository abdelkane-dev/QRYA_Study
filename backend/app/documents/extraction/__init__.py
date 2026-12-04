"""Registre des extracteurs par extension."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from ..errors import ExtractionError
from ..ocr import OcrEngine
from .base import ExtractedDocument, ExtractedPage, ExtractionLimits
from .docx import extract_docx
from .media import extract_image, extract_media
from .pdf import extract_pdf
from .pptx import extract_pptx
from .txt import extract_txt

Extractor = Callable[[Path, ExtractionLimits, Optional[OcrEngine]], ExtractedDocument]

EXTRACTORS: dict[str, Extractor] = {
    "pdf": extract_pdf,
    "txt": extract_txt,
    "docx": extract_docx,
    "pptx": extract_pptx,
    # Via Gemini si configuré ; sinon erreurs explicites (ocr_unavailable / transcription_unavailable).
    "png": extract_image,
    "jpg": extract_image,
    "jpeg": extract_image,
    "webp": extract_image,
    "mp3": extract_media,
    "wav": extract_media,
    "m4a": extract_media,
    "mp4": extract_media,
    "mov": extract_media,
    "webm": extract_media,
}


def normalize_extension(extension: str) -> str:
    return (extension or "").strip().lower().lstrip(".")


def register_extractor(extension: str, extractor: Extractor) -> None:
    EXTRACTORS[normalize_extension(extension)] = extractor


def get_extractor(extension: str) -> Extractor:
    ext = normalize_extension(extension)
    try:
        return EXTRACTORS[ext]
    except KeyError:
        raise ExtractionError(f"Format non pris en charge : « {ext or '?'} ».", "unsupported_format") from None


def extract(
    path: Path,
    extension: str,
    limits: ExtractionLimits | None = None,
    ocr: OcrEngine | None = None,
) -> ExtractedDocument:
    return get_extractor(extension)(Path(path), limits or ExtractionLimits(), ocr)


__all__ = [
    "EXTRACTORS", "ExtractedDocument", "ExtractedPage", "ExtractionLimits",
    "extract", "get_extractor", "normalize_extension", "register_extractor",
]
