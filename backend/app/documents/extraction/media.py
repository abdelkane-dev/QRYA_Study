"""Images (OCR) et audio/vidéo (transcription), via Gemini si configuré.

Aucun texte n'est jamais simulé : sans moteur, ``ExtractionError`` explicite
(``ocr_unavailable`` / ``transcription_unavailable``).

Repères de source conservés :
- image : ``page=1`` ;
- audio/vidéo : ``section`` = horodatage « mm:ss–mm:ss » du passage (``page`` reste None).
"""
from __future__ import annotations

from pathlib import Path

from .. import ocr as ocr_mod
from ..errors import ExtractionError
from ..ocr import OcrEngine
from .base import ExtractedDocument, ExtractedPage, ExtractionLimits

GROUP_MAX_CHARS = 1500  # taille maximale (caractères) d'un bloc de transcription avant de changer de repère


def extract_image(path: Path, limits: ExtractionLimits, ocr: OcrEngine | None = None) -> ExtractedDocument:
    engine = ocr_mod.require_ocr(ocr)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ExtractionError("Image illisible.", "corrupt_file") from exc
    check_size = getattr(engine, "check_size", None)
    if check_size is not None:
        check_size(len(data))
    text = engine.image_to_text(data)
    if not text.strip():
        raise ExtractionError("Aucun texte reconnu dans l'image.", "no_text")
    doc = ExtractedDocument(pages=[ExtractedPage(page=1, text=text)], metadata={"format": "image", "ocr": engine.name})
    doc.add_warning("Texte lu par OCR : la qualité dépend de l'image, relisez avant de réviser.")
    return doc


def _group_segments(segments, max_chars: int = GROUP_MAX_CHARS) -> list[ExtractedPage]:
    """Regroupe les passages en blocs ~max_chars ; chaque bloc porte son repère « mm:ss–mm:ss »."""
    from ..gemini_media import format_timestamp

    pages: list[ExtractedPage] = []
    block: list = []
    size = 0

    def flush() -> None:
        if not block:
            return
        stamps = [s.start_s for s in block if s.start_s is not None]
        section = None
        if stamps:
            first, last = format_timestamp(stamps[0]), format_timestamp(stamps[-1])
            section = first if first == last else f"{first}–{last}"
        pages.append(ExtractedPage(page=None, text=" ".join(s.text for s in block), section=section))

    for seg in segments:
        if block and size + len(seg.text) > max_chars:
            flush()
            block, size = [], 0
        block.append(seg)
        size += len(seg.text) + 1
    flush()
    return pages


def extract_media(path: Path, limits: ExtractionLimits, ocr: OcrEngine | None = None) -> ExtractedDocument:
    # Un moteur passé en paramètre qui sait transcrire (ex. Gemini) est utilisé tel quel.
    candidate = ocr if ocr is not None and hasattr(ocr, "transcribe") else None
    transcriber = ocr_mod.require_transcriber(candidate or ocr_mod.get_default_transcriber())

    segments_fn = getattr(transcriber, "transcribe_segments", None)
    if segments_fn is None:  # transcripteur « texte seul » : pas d'horodatage disponible
        text = transcriber.transcribe(str(path))
        if not text.strip():
            raise ExtractionError("Aucune parole détectée dans le média.", "no_text")
        return ExtractedDocument(
            pages=[ExtractedPage(page=None, text=text)],
            metadata={"format": "media", "transcriber": transcriber.name},
        )

    transcript = segments_fn(str(path))
    pages = _group_segments(transcript.segments)
    if not pages:
        raise ExtractionError("Aucune parole détectée dans le média.", "no_text")
    doc = ExtractedDocument(pages=pages, metadata={"format": "media", "transcriber": transcriber.name})
    doc.add_warning("Transcription automatique : peut contenir des erreurs, relisez avant de réviser.")
    if transcript.truncated:
        doc.add_warning("La transcription a été tronquée (limite de taille de réponse atteinte) : la fin du média manque.")
    return doc
