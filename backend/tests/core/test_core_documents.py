from __future__ import annotations

import io
import zipfile

import pytest

from app.services import integrations
from app.services.upload_validation import sanitize_filename
from app.storage import LocalFileStorage, StorageError
from helpers_core import API, TXT, assert_error, make_course, upload


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_upload_txt_processed_in_background(client, alice, fake_processing, settings):
    cid = make_course(client, alice)
    r = upload(client, alice, cid)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "uploaded" and doc["original_filename"] == "cours.txt"
    assert doc["mime_type"] == "text/plain" and doc["size_bytes"] == len(TXT)

    # TestClient exécute la tâche de fond après la réponse.
    doc = client.get(f"{API}/documents/{doc['id']}", headers=alice).json()
    assert doc["status"] == "ready" and doc["chunk_count"] == 3 and doc["error_message"] is None
    chunks = client.get(f"{API}/documents/{doc['id']}/chunks", headers=alice).json()
    assert chunks["total"] == 3 and chunks["items"][0]["text"].startswith("Photosynthese")
    assert client.get(f"{API}/courses/{cid}", headers=alice).json()["document_count"] == 1

    # Fichier stocké en privé sous une clé serveur (jamais le nom fourni)
    stored = list((settings.STORAGE_DIR).rglob("*.txt"))
    assert len(stored) == 1 and stored[0].name == f"{doc['id']}.txt"


@pytest.mark.parametrize("name,data,status,code", [
    ("virus.exe", b"MZ\x90\x00", 415, "unsupported_file_type"),
    ("script.html", b"<script>", 415, "unsupported_file_type"),
    ("sans_extension", b"bonjour", 422, "invalid_filename"),
    ("vide.txt", b"", 422, "empty_file"),
    ("faux.pdf", b"ceci n'est pas un pdf", 422, "invalid_file_content"),
    ("faux.docx", b"PK\x03\x04pas vraiment un zip", 422, "invalid_file_content"),
    ("binaire.txt", b"abc\x00def", 422, "invalid_file_content"),
])
def test_upload_rejected_files(client, alice, name, data, status, code):
    cid = make_course(client, alice)
    assert_error(upload(client, alice, cid, name=name, data=data, content_type="application/pdf"), status, code)
    assert client.get(f"{API}/courses/{cid}/documents", headers=alice).json()["total"] == 0


def test_upload_zip_disguised_as_docx_and_pptx_mismatch(client, alice):
    cid = make_course(client, alice)
    plain_zip = _zip({"hello.txt": b"hi"})
    assert_error(upload(client, alice, cid, name="x.docx", data=plain_zip), 422, "invalid_file_content")
    docx_like = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"})
    assert_error(upload(client, alice, cid, name="x.pptx", data=docx_like), 422, "invalid_file_content")


def test_upload_valid_ooxml_and_pdf_signatures_accepted(client, alice, monkeypatch):
    monkeypatch.setattr(integrations, "process_file", lambda *a: (_ for _ in ()).throw(RuntimeError("stop")))
    cid = make_course(client, alice)
    docx_like = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"})
    assert upload(client, alice, cid, name="ok.docx", data=docx_like).status_code == 201
    assert upload(client, alice, cid, name="ok.pdf", data=b"%PDF-1.7\n...").status_code == 201


def test_upload_too_large(client, alice):
    cid = make_course(client, alice)
    big = b"a" * (1024 * 1024 + 10)  # MAX_UPLOAD_MB=1 dans les tests
    assert_error(upload(client, alice, cid, name="gros.txt", data=big), 413, "file_too_large")


def test_body_limit_middleware_rejects_huge_requests(client, alice):
    cid = make_course(client, alice)
    huge = b"a" * (3 * 1024 * 1024)
    r = upload(client, alice, cid, name="enorme.txt", data=huge)
    assert_error(r, 413, "payload_too_large")
    assert_error(client.post(f"{API}/courses", content=b"x" * (3 * 1024 * 1024), headers={
        **alice, "Content-Type": "application/json"}), 413, "payload_too_large")


def test_path_traversal_filename_is_neutralized(client, alice, fake_processing, settings):
    cid = make_course(client, alice)
    r = upload(client, alice, cid, name="../../../etc/passwd.txt")
    assert r.status_code == 201
    assert r.json()["original_filename"] == "passwd.txt"
    r = upload(client, alice, cid, name="..\\..\\Windows\\win.ini.txt")
    assert r.json()["original_filename"] == "win.ini.txt"
    for f in settings.STORAGE_DIR.rglob("*"):
        assert f.resolve().is_relative_to(settings.STORAGE_DIR.resolve())


@pytest.mark.parametrize("raw,expected", [
    ("cours.PDF", "cours.pdf"),
    ("/tmp/a b.txt", "a b.txt"),
    ("C:\\Users\\x\\notes.docx", "notes.docx"),
    ("évaluation\u0000\u202e.txt", "évaluation.txt"),
    ("..txt", None),
    ("", None),
])
def test_sanitize_filename(raw, expected):
    from app.services.upload_validation import UploadRejected
    if expected is None:
        with pytest.raises(UploadRejected):
            sanitize_filename(raw)
    else:
        assert sanitize_filename(raw) == expected


def test_storage_refuses_unsafe_keys(tmp_path):
    st = LocalFileStorage(tmp_path / "s")
    for key in ("../x.txt", "a/../../b.txt", "/etc/passwd", "abc.txt"):
        with pytest.raises(StorageError):
            st.save(key, b"x")


def test_processing_failure_sets_failed_status(client, alice, monkeypatch):
    from app.documents.errors import ExtractionError

    def boom(path, ext, doc_id):
        raise ExtractionError("PDF protégé par mot de passe.")

    monkeypatch.setattr(integrations, "process_file", boom)
    cid = make_course(client, alice)
    doc_id = upload(client, alice, cid).json()["id"]
    doc = client.get(f"{API}/documents/{doc_id}", headers=alice).json()
    assert doc["status"] == "failed" and "mot de passe" in doc["error_message"]


def test_processing_unexpected_error_hides_details(client, alice, monkeypatch):
    def crash(path, ext, doc_id):
        raise RuntimeError("C:\\chemin\\interne secret")

    monkeypatch.setattr(integrations, "process_file", crash)
    cid = make_course(client, alice)
    doc_id = upload(client, alice, cid).json()["id"]
    doc = client.get(f"{API}/documents/{doc_id}", headers=alice).json()
    assert doc["status"] == "failed" and "secret" not in doc["error_message"]


def test_real_document_pipeline_txt(client, alice):
    """Intégration avec le vrai pipeline doc-pipeline (app.documents), sans faux."""
    pytest.importorskip("app.documents.processing")
    cid = make_course(client, alice)
    text = ("La photosynthèse transforme l'énergie lumineuse en énergie chimique. " * 30).encode()
    doc_id = upload(client, alice, cid, name="reel.txt", data=text).json()["id"]
    doc = client.get(f"{API}/documents/{doc_id}", headers=alice).json()
    assert doc["status"] == "ready", doc
    assert doc["chunk_count"] >= 1


def test_document_isolation_and_delete(client, alice, bob, fake_processing, settings):
    cid = make_course(client, alice)
    doc_id = upload(client, alice, cid).json()["id"]
    assert_error(upload(client, bob, cid), 404)  # Bob ne peut pas importer dans le cours d'Alice
    assert_error(client.get(f"{API}/documents/{doc_id}", headers=bob), 404)
    assert_error(client.get(f"{API}/documents/{doc_id}/chunks", headers=bob), 404)
    assert_error(client.get(f"{API}/courses/{cid}/documents", headers=bob), 404)
    assert_error(client.delete(f"{API}/documents/{doc_id}", headers=bob), 404)

    assert client.delete(f"{API}/documents/{doc_id}", headers=alice).status_code == 204
    assert_error(client.get(f"{API}/documents/{doc_id}", headers=alice), 404)
    assert not list(settings.STORAGE_DIR.rglob("*.txt"))


def test_delete_course_removes_files(client, alice, fake_processing, settings):
    cid = make_course(client, alice)
    upload(client, alice, cid)
    assert list(settings.STORAGE_DIR.rglob("*.txt"))
    assert client.delete(f"{API}/courses/{cid}", headers=alice).status_code == 204
    assert not list(settings.STORAGE_DIR.rglob("*.txt"))
