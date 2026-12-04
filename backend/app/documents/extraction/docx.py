"""Extraction DOCX : titres/styles conservés comme sections, tableaux en texte."""
from __future__ import annotations

from pathlib import Path

from ..errors import ExtractionError
from ..ocr import OcrEngine
from .base import ExtractedDocument, ExtractedPage, ExtractionLimits


def _heading_level(style_name: str) -> int | None:
    name = (style_name or "").strip().lower()
    if name in ("title", "titre"):
        return 0
    for prefix in ("heading ", "titre "):
        rest = name[len(prefix):].strip()
        if name.startswith(prefix) and rest.isdigit():
            return int(rest)
    return None


def extract_docx(path: Path, limits: ExtractionLimits, ocr: OcrEngine | None = None) -> ExtractedDocument:
    try:
        import docx as python_docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = python_docx.Document(str(path))
    except Exception as exc:
        raise ExtractionError("Fichier DOCX illisible ou corrompu.", "corrupt_file") from exc

    pages: list[ExtractedPage] = []
    section: str | None = None
    buffer: list[str] = []
    total = 0

    def flush() -> None:
        nonlocal buffer
        text = "\n".join(buffer).strip()
        if text:
            pages.append(ExtractedPage(page=None, text=text, section=section))
        buffer = []

    try:
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                par = Paragraph(child, document)
                text = par.text.strip()
                if not text:
                    buffer.append("")
                    continue
                style = par.style.name if par.style is not None else ""
                if _heading_level(style) is not None:
                    flush()
                    section = text
                buffer.append(text)  # le titre fait partie du texte de sa section
                total += len(text)
            elif tag == "tbl":
                table = Table(child, document)
                for row in table.rows:
                    cells: list[str] = []
                    for cell in row.cells:
                        value = cell.text.strip().replace("\n", " ")
                        if value and (not cells or cells[-1] != value):  # cellules fusionnées répétées
                            cells.append(value)
                    line = " | ".join(cells)
                    if line:
                        buffer.append(line)
                        total += len(line)
                buffer.append("")
            if total > limits.max_text_chars:
                raise ExtractionError(
                    f"Texte extrait trop volumineux (plus de {limits.max_text_chars} caractères).",
                    "text_too_large",
                )
        flush()
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("Structure DOCX invalide.", "corrupt_file") from exc

    return ExtractedDocument(pages=pages, metadata={"format": "docx", "section_count": len(pages)})
