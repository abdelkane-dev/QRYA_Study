"""Extraction PPTX : une diapo = une « page », notes incluses."""
from __future__ import annotations

from pathlib import Path

from ..errors import ExtractionError
from ..ocr import OcrEngine
from .base import ExtractedDocument, ExtractedPage, ExtractionLimits


def _shape_texts(shape) -> list[str]:
    out: list[str] = []
    if hasattr(shape, "shapes"):  # groupe de formes
        for sub in shape.shapes:
            out.extend(_shape_texts(sub))
        return out
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            line = " | ".join(c for c in cells if c)
            if line:
                out.append(line)
        return out
    if getattr(shape, "has_text_frame", False):
        text = shape.text_frame.text.strip()
        if text:
            out.append(text)
    return out


def extract_pptx(path: Path, limits: ExtractionLimits, ocr: OcrEngine | None = None) -> ExtractedDocument:
    try:
        from pptx import Presentation

        prs = Presentation(str(path))
        slides = list(prs.slides)
    except Exception as exc:
        raise ExtractionError("Fichier PPTX illisible ou corrompu.", "corrupt_file") from exc

    if len(slides) > limits.max_pages:
        raise ExtractionError(
            f"Présentation trop longue : {len(slides)} diapos (maximum {limits.max_pages}).",
            "too_many_pages",
        )
    pages: list[ExtractedPage] = []
    total = 0
    try:
        for number, slide in enumerate(slides, start=1):
            title = None
            title_shape = slide.shapes.title
            if title_shape is not None and title_shape.has_text_frame:
                title = title_shape.text_frame.text.strip() or None
            parts: list[str] = []
            for shape in slide.shapes:
                parts.extend(_shape_texts(shape))
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame
                note_text = notes.text.strip() if notes is not None else ""
                if note_text:
                    parts.append("Notes : " + note_text)
            text = "\n".join(parts).strip()
            total += len(text)
            if total > limits.max_text_chars:
                raise ExtractionError(
                    f"Texte extrait trop volumineux (plus de {limits.max_text_chars} caractères).",
                    "text_too_large",
                )
            pages.append(ExtractedPage(page=number, text=text, section=title))
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("Structure PPTX invalide.", "corrupt_file") from exc

    return ExtractedDocument(pages=pages, metadata={"format": "pptx", "page_count": len(slides)})
