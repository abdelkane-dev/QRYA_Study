import time

import pytest

from app.contracts.generation import ContextChunk
from app.documents import ExtractionError, process_file, select_chunks
from conftest import LOREM, make_pdf


@pytest.mark.parametrize("fixture,ext,paged", [("pdf_file", "pdf", True), ("pptx_file", "pptx", True),
                                                ("docx_file", "docx", False), ("txt_file", "txt", False)])
def test_process_each_format(request, fixture, ext, paged):
    path = request.getfixturevalue(fixture)
    result = process_file(path, f".{ext.upper()}", "doc-1")
    assert result.chunks
    assert [c.index for c in result.chunks] == list(range(len(result.chunks)))
    assert (result.page_count is not None) == paged
    assert all(c.text.strip() for c in result.chunks)
    assert result.warnings == []


def test_pdf_pages_propagate_to_chunks(pdf_file):
    result = process_file(pdf_file, "pdf", "d")
    assert result.page_count == 2
    assert {c.page for c in result.chunks} == {1, 2}


def test_docx_sections_propagate(docx_file):
    result = process_file(docx_file, "docx", "d")
    assert {c.section for c in result.chunks} == {"Introduction", "La cellule"}


def test_scanned_pdf_without_ocr_raises_no_text(tmp_path):
    path = make_pdf(tmp_path / "scan.pdf", ["", ""])
    with pytest.raises(ExtractionError) as e:
        process_file(path, "pdf", "d")
    assert e.value.code == "no_text"
    assert "scanné" in e.value.message


def test_partially_scanned_pdf_warns(tmp_path):
    path = make_pdf(tmp_path / "mix.pdf", [LOREM, "", LOREM])
    result = process_file(path, "pdf", "d")
    assert any("scannées" in w for w in result.warnings)
    assert {c.page for c in result.chunks} == {1, 3}


def test_corrupt_files_raise_extraction_error(tmp_path):
    for ext in ("pdf", "docx", "pptx"):
        p = tmp_path / f"bad.{ext}"
        p.write_bytes(b"garbage" * 20)
        with pytest.raises(ExtractionError) as e:
            process_file(p, ext, "d")
        assert e.value.code == "corrupt_file"


def test_empty_missing_and_unsupported(tmp_path):
    empty = tmp_path / "e.txt"
    empty.write_bytes(b"")
    with pytest.raises(ExtractionError) as e:
        process_file(empty, "txt", "d")
    assert e.value.code == "empty_file"
    with pytest.raises(ExtractionError) as e:
        process_file(tmp_path / "nope.txt", "txt", "d")
    assert e.value.code == "file_not_found"
    exe = tmp_path / "a.exe"
    exe.write_bytes(b"MZ")
    with pytest.raises(ExtractionError) as e:
        process_file(exe, "exe", "d")
    assert e.value.code == "unsupported_format"


def test_whitespace_only_txt_has_no_text(tmp_path):
    p = tmp_path / "w.txt"
    p.write_text("   \n\n  \n", encoding="utf-8")
    with pytest.raises(ExtractionError) as e:
        process_file(p, "txt", "d")
    assert e.value.code == "no_text"


def test_limits_are_configurable(tmp_path, pdf_file, txt_file):
    with pytest.raises(ExtractionError) as e:
        process_file(pdf_file, "pdf", "d", max_pages=1)
    assert e.value.code == "too_many_pages"
    with pytest.raises(ExtractionError) as e:
        process_file(txt_file, "txt", "d", max_text_chars=50)
    assert e.value.code == "text_too_large"
    with pytest.raises(ExtractionError) as e:
        process_file(txt_file, "txt", "d", max_file_bytes=10)
    assert e.value.code == "file_too_large"


def test_large_document_end_to_end(tmp_path):
    paragraph = "Une phrase de cours sur les systèmes distribués et la tolérance aux pannes. " * 12
    p = tmp_path / "gros.txt"
    p.write_text(("\n\n".join(paragraph for _ in range(2000))), encoding="utf-8")  # ~1,8 Mo
    start = time.perf_counter()
    result = process_file(p, "txt", "d")
    elapsed = time.perf_counter() - start
    assert len(result.chunks) > 1000
    assert all(len(c.text) <= 800 for c in result.chunks)
    assert elapsed < 30

    ctx = [ContextChunk(chunk_id=str(c.index), document_id="d", page=c.page, text=c.text) for c in result.chunks]
    picked = select_chunks(ctx, "tolérance pannes", 12_000)
    assert 0 < sum(len(c.text) for c in picked) <= 12_000


def test_large_pdf_many_pages(tmp_path):
    body = LOREM.replace(". ", ".\n")
    pages = [f"Chapitre {i}\n{body}Fin du chapitre {i}\nRéférence interne {i}" for i in range(1, 61)]
    path = make_pdf(tmp_path / "long.pdf", pages)
    result = process_file(path, "pdf", "d")
    assert result.page_count == 60
    assert {c.page for c in result.chunks} == set(range(1, 61))


def test_pipeline_never_leaks_other_exceptions(tmp_path, monkeypatch):
    import app.documents.processing as processing

    p = tmp_path / "a.txt"
    p.write_text("contenu", encoding="utf-8")
    monkeypatch.setattr(processing, "clean_document", lambda d: 1 / 0)
    with pytest.raises(ExtractionError) as e:
        process_file(p, "txt", "d")
    assert e.value.code == "processing_error"
