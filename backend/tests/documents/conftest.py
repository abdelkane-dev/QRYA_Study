"""Fixtures : de VRAIS petits fichiers générés à la volée."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

LOREM = (
    "La mitochondrie est l'organite responsable de la respiration cellulaire. "
    "Elle produit l'ATP grâce à la chaîne respiratoire située dans la membrane interne. "
    "Le noyau contient le matériel génétique de la cellule. "
)


def make_pdf(path: Path, pages: list[str]) -> Path:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        if text:
            y = 72
            for line in text.split("\n"):
                page.insert_text((72, y), line, fontsize=11)
                y += 16
    doc.save(str(path))
    doc.close()
    return path


@pytest.fixture
def pdf_file(tmp_path: Path) -> Path:
    return make_pdf(
        tmp_path / "cours.pdf",
        [
            "Chapitre 1 : la cellule\n" + LOREM,
            "Chapitre 2 : l'ADN\nL'ADN est une molécule en double hélice. " * 2,
        ],
    )


@pytest.fixture
def docx_file(tmp_path: Path) -> Path:
    import docx

    d = docx.Document()
    d.add_heading("Introduction", level=1)
    d.add_paragraph("Ce cours présente les bases de la biologie cellulaire.")
    d.add_heading("La cellule", level=1)
    d.add_paragraph(LOREM)
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Organite"
    table.cell(0, 1).text = "Fonction"
    table.cell(1, 0).text = "Ribosome"
    table.cell(1, 1).text = "Synthèse des protéines"
    path = tmp_path / "cours.docx"
    d.save(str(path))
    return path


@pytest.fixture
def pptx_file(tmp_path: Path) -> Path:
    from pptx import Presentation

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "La cellule"
    s1.placeholders[1].text = "Unité de base du vivant"
    s1.notes_slide.notes_text_frame.text = "Insister sur la théorie cellulaire"
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Le noyau"
    s2.placeholders[1].text = "Contient l'ADN"
    path = tmp_path / "cours.pptx"
    prs.save(str(path))
    return path


@pytest.fixture
def txt_file(tmp_path: Path) -> Path:
    path = tmp_path / "cours.txt"
    path.write_text(LOREM * 3, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _no_ambient_engine_config(monkeypatch):
    """Tests hermétiques : la configuration Gemini de la machine (.env, variables) ne doit jamais
    influencer les tests, et aucun test ne doit pouvoir appeler un vrai fournisseur."""
    import os

    for name in list(os.environ):
        if name.startswith(("API_ENGINE_", "MEDIA_")):
            monkeypatch.delenv(name, raising=False)
