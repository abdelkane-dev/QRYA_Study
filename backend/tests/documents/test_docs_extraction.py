import pytest

from app.documents.errors import ExtractionError
from app.documents.extraction import EXTRACTORS, ExtractionLimits, extract, get_extractor
from app.documents.extraction.txt import decode_bytes
from conftest import LOREM, make_pdf


def test_pdf_keeps_pages(pdf_file):
    doc = extract(pdf_file, "pdf")
    assert [p.page for p in doc.pages] == [1, 2]
    assert "mitochondrie" in doc.pages[0].text
    assert "double hélice" in doc.pages[1].text
    assert doc.metadata["page_count"] == 2
    assert doc.warnings == []


def test_pdf_scanned_page_warning(tmp_path):
    path = make_pdf(tmp_path / "mix.pdf", [LOREM, "", LOREM])
    doc = extract(path, "pdf")
    assert doc.metadata["scanned_pages"] == [2]
    assert any("scannées" in w and "2" in w for w in doc.warnings)


def test_pdf_ocr_used_when_engine_available(tmp_path):
    class FakeOcr:
        name = "fake"

        def is_available(self):
            return True

        def image_to_text(self, image_bytes, language="fra+eng"):
            assert image_bytes[:4] == b"\x89PNG"
            return "Texte reconnu par l'OCR de test, assez long pour compter."

    path = make_pdf(tmp_path / "scan.pdf", [""])
    doc = extract(path, "pdf", ocr=FakeOcr())
    assert "OCR de test" in doc.pages[0].text
    assert doc.metadata["ocr_pages"] == [1]
    assert len(doc.warnings) == 1 and "OCR (fake)" in doc.warnings[0]


def test_pdf_too_many_pages(tmp_path):
    path = make_pdf(tmp_path / "big.pdf", [LOREM] * 4)
    with pytest.raises(ExtractionError) as e:
        extract(path, "pdf", ExtractionLimits(max_pages=3))
    assert e.value.code == "too_many_pages"


def test_pdf_corrupt(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"ceci n'est pas un pdf du tout" * 5)
    with pytest.raises(ExtractionError) as e:
        extract(path, "pdf")
    assert e.value.code == "corrupt_file"


def test_pdf_truncated_is_error(tmp_path, pdf_file):
    path = tmp_path / "cut.pdf"
    path.write_bytes(pdf_file.read_bytes()[:200])
    with pytest.raises(ExtractionError):
        extract(path, "pdf")


def test_txt_utf8(txt_file):
    doc = extract(txt_file, "txt")
    assert doc.pages[0].page is None
    assert "ATP" in doc.pages[0].text
    assert doc.metadata["encoding"] == "utf-8"


def test_txt_latin1_and_cp1252(tmp_path):
    p = tmp_path / "l1.txt"
    p.write_bytes("Les étudiants préparent l'été à Bamako. Très bien !".encode("cp1252"))
    doc = extract(p, "txt")
    assert "étudiants" in doc.pages[0].text and "été" in doc.pages[0].text
    assert "�" not in doc.pages[0].text


def test_txt_bom_and_utf16():
    assert decode_bytes("﻿bonjour é".encode("utf-8"))[0] == "bonjour é"
    assert decode_bytes("bonjour é".encode("utf-16"))[0] == "bonjour é"


def test_txt_binary_rejected(tmp_path):
    p = tmp_path / "bin.txt"
    p.write_bytes(b"\x00\x01\x02\x03" * 100)
    with pytest.raises(ExtractionError) as e:
        extract(p, "txt")
    assert e.value.code == "corrupt_file"


def test_docx_sections_and_tables(docx_file):
    doc = extract(docx_file, "docx")
    assert [p.section for p in doc.pages] == ["Introduction", "La cellule"]
    assert "Ribosome | Synthèse des protéines" in doc.pages[1].text
    assert "Organite | Fonction" in doc.pages[1].text


def test_docx_corrupt(tmp_path):
    p = tmp_path / "bad.docx"
    p.write_bytes(b"PK\x03\x04 faux docx")
    with pytest.raises(ExtractionError) as e:
        extract(p, "docx")
    assert e.value.code == "corrupt_file"


def test_pptx_slides_and_notes(pptx_file):
    doc = extract(pptx_file, "pptx")
    assert [p.page for p in doc.pages] == [1, 2]
    assert doc.pages[0].section == "La cellule"
    assert "Unité de base du vivant" in doc.pages[0].text
    assert "Notes : Insister sur la théorie cellulaire" in doc.pages[0].text
    assert doc.metadata["page_count"] == 2


def test_pptx_corrupt(tmp_path):
    p = tmp_path / "bad.pptx"
    p.write_bytes(b"rien")
    with pytest.raises(ExtractionError) as e:
        extract(p, "pptx")
    assert e.value.code == "corrupt_file"


def test_registry_and_unsupported(tmp_path):
    assert get_extractor(".PDF") is EXTRACTORS["pdf"]
    with pytest.raises(ExtractionError) as e:
        get_extractor("exe")
    assert e.value.code == "unsupported_format"


def test_image_and_media_are_honestly_unavailable(tmp_path, monkeypatch):
    import app.documents.ocr as ocr

    monkeypatch.setattr(ocr, "get_default_ocr_engine", lambda: None)
    img = tmp_path / "a.png"
    img.write_bytes(b"\x89PNG fake")
    with pytest.raises(ExtractionError) as e:
        extract(img, "png")
    assert e.value.code == "ocr_unavailable"
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"ID3 fake")
    with pytest.raises(ExtractionError) as e:
        extract(audio, "mp3")
    assert e.value.code == "transcription_unavailable"
