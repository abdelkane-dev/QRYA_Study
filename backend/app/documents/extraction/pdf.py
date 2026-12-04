"""Extraction PDF via PyMuPDF (pages conservées)."""
from __future__ import annotations

from pathlib import Path

from .. import ocr as ocr_mod
from ..errors import ExtractionError
from ..ocr import OcrEngine
from .base import ExtractedDocument, ExtractedPage, ExtractionLimits

# Une page avec moins de caractères « utiles » est considérée comme probablement scannée.
SCANNED_PAGE_MIN_CHARS = 25


def extract_pdf(path: Path, limits: ExtractionLimits, ocr: OcrEngine | None = None) -> ExtractedDocument:
    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24.3
    except ImportError:  # anciennes versions
        import fitz

    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        raise ExtractionError("PDF illisible ou corrompu.", "corrupt_file") from exc

    try:
        if doc.needs_pass or doc.is_encrypted:
            raise ExtractionError("PDF protégé par mot de passe.", "encrypted_file")
        page_count = doc.page_count
        if page_count == 0:
            raise ExtractionError("PDF sans page.", "no_text")
        if page_count > limits.max_pages:
            raise ExtractionError(
                f"Document trop long : {page_count} pages (maximum {limits.max_pages}).",
                "too_many_pages",
            )

        pages: list[ExtractedPage] = []
        total = 0
        engine: OcrEngine | None = ocr
        engine_resolved = ocr is not None  # moteur par défaut cherché seulement si une page est scannée
        ocr_pages: list[int] = []
        skipped_ocr: list[int] = []
        for index in range(page_count):
            try:
                page = doc.load_page(index)
                text = page.get_text("text") or ""
            except Exception as exc:
                raise ExtractionError(f"Lecture impossible de la page {index + 1}.", "corrupt_file") from exc

            if len(text.strip()) < SCANNED_PAGE_MIN_CHARS:
                if not engine_resolved:
                    engine, engine_resolved = ocr_mod.get_default_ocr_engine(), True
                if engine is not None and engine.is_available():
                    max_ocr = getattr(engine, "max_ocr_pages", None)  # plafond de coût (Gemini)
                    if max_ocr is not None and len(ocr_pages) >= max_ocr:
                        skipped_ocr.append(index + 1)
                    else:
                        try:
                            png = page.get_pixmap(dpi=200).tobytes("png")
                            text = engine.image_to_text(png)
                            ocr_pages.append(index + 1)
                        except ExtractionError:
                            raise
                        except Exception as exc:
                            raise ExtractionError(f"OCR impossible page {index + 1}.", "ocr_failed") from exc
            total += len(text)
            if total > limits.max_text_chars:
                raise ExtractionError(
                    f"Texte extrait trop volumineux (plus de {limits.max_text_chars} caractères).",
                    "text_too_large",
                )
            pages.append(ExtractedPage(page=index + 1, text=text))

        extracted = ExtractedDocument(pages=pages, metadata={"page_count": page_count, "format": "pdf"})
        if ocr_pages:
            extracted.metadata["ocr_pages"] = ocr_pages
            extracted.add_warning(
                f"Pages lues par OCR ({engine.name}) : {_fmt_pages(ocr_pages)}. "  # type: ignore[union-attr]
                "La qualité dépend du scan, relisez avant de réviser."
            )
        if skipped_ocr:
            extracted.add_warning(
                f"OCR limité à {len(ocr_pages)} page(s) (MEDIA_OCR_MAX_PAGES) : pages non lues : {_fmt_pages(skipped_ocr)}."
            )
        # Pages encore (quasi) vides : signalées, même si l'OCR a été tenté.
        empty = [p.page for p in pages if len(p.text.strip()) < SCANNED_PAGE_MIN_CHARS]
        if empty:
            extracted.metadata["scanned_pages"] = empty
            tail = " sans texte reconnu." if ocr_pages else ". L'OCR est requis pour les lire."
            extracted.add_warning(
                "Pages probablement scannées (peu ou pas de texte extractible) : " + _fmt_pages(empty) + tail
            )
        return extracted
    finally:
        doc.close()


def _fmt_pages(pages: list[int], limit: int = 15) -> str:
    shown = ", ".join(str(p) for p in pages[:limit])
    return shown + (f" … (+{len(pages) - limit})" if len(pages) > limit else "")
