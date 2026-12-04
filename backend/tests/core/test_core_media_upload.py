"""Import des médias (images, audio, vidéo) : signatures, limites par catégorie, échec clair sans clé."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.document_service import needs_long_extraction
from app.services.upload_validation import (
    MEDIA_EXTENSIONS,
    UploadRejected,
    is_media_extension,
    size_limit_for,
    validate_upload,
)
from helpers_core import API, assert_error, auth, make_course, upload

MB = 1024 * 1024

# Contenus minimaux avec la bonne signature (magic bytes), par extension.
VALID = {
    "png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 32,
    "jpg": b"\xff\xd8\xff\xe0" + b"\x00" * 32,
    "jpeg": b"\xff\xd8\xff\xdb" + b"\x00" * 32,
    "webp": b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16,
    "wav": b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 16,
    "mp3": b"ID3\x04\x00\x00" + b"\x00" * 32,
    "m4a": b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 32,
    "mp4": b"\x00\x00\x00\x20ftypisom" + b"\x00" * 32,
    "mov": b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 32,
    "webm": b"\x1a\x45\xdf\xa3\x9fB\x86\x81\x01B\xf7\x81\x01B\x82\x84webm" + b"\x00" * 32,
}


def test_every_media_extension_has_a_signature_check():
    assert set(VALID) == set(MEDIA_EXTENSIONS)


@pytest.mark.parametrize("ext,data", VALID.items())
def test_valid_signatures_accepted(ext, data):
    vf = validate_upload(f"fichier.{ext}", data, MB)
    assert vf.extension == ext and "/" in vf.mime_type


def test_mp3_frame_sync_without_id3_is_accepted():
    assert validate_upload("a.mp3", b"\xff\xfb\x90\x00" + b"\x00" * 32, MB).extension == "mp3"


@pytest.mark.parametrize("name,data", [
    ("faux.png", b"ceci est du texte"),
    ("faux.jpg", VALID["png"]),            # PNG déguisé en JPEG
    ("faux.webp", VALID["wav"]),           # RIFF mais pas WEBP
    ("faux.wav", VALID["webp"]),           # RIFF mais pas WAVE
    ("faux.mp3", b"MZ\x90\x00 programme windows"),
    ("faux.m4a", VALID["mp3"]),
    ("faux.mp4", b"<html>pas une video</html>"),
    ("faux.mov", b"abcdefghijklmnop"),
    ("faux.webm", b"\x1a\x45\xdf\xa3\x9fB\x86\x81\x01B\xf7\x81\x01B\x82\x88matroska" + b"\x00" * 32),  # .mkv
    ("script.png", b"<script>alert(1)</script>"),
])
def test_invalid_signatures_rejected(name, data):
    with pytest.raises(UploadRejected) as e:
        validate_upload(name, data, MB)
    assert e.value.code == "invalid_file_content" and e.value.status_code == 422


def test_unknown_extensions_still_refused_with_media_list_in_message():
    with pytest.raises(UploadRejected) as e:
        validate_upload("film.avi", b"RIFF....AVI ", MB)
    assert e.value.code == "unsupported_file_type" and e.value.status_code == 415 and "mp4" in e.value.message


def test_size_limits_are_distinct_per_category():
    # documents : 1 Mo ; médias : 3 Mo
    big = 2 * MB
    with pytest.raises(UploadRejected) as e:
        validate_upload("cours.txt", b"a" * big, MB, 3 * MB)
    assert e.value.code == "file_too_large" and e.value.status_code == 413 and "1 Mo" in e.value.message
    assert validate_upload("cours.mp3", VALID["mp3"] + b"\x00" * big, MB, 3 * MB).extension == "mp3"
    with pytest.raises(UploadRejected) as e:
        validate_upload("cours.mp3", VALID["mp3"] + b"\x00" * (4 * MB), MB, 3 * MB)
    assert e.value.code == "file_too_large" and "3 Mo" in e.value.message
    # Sans limite média explicite : la limite des documents s'applique à tout (comportement historique).
    with pytest.raises(UploadRejected):
        validate_upload("cours.mp3", VALID["mp3"] + b"\x00" * big, MB)


def test_size_limit_for_uses_untrusted_name_safely():
    assert size_limit_for("a.MP4", 1, 9) == 9 and size_limit_for("a.pdf", 1, 9) == 1
    assert size_limit_for(None, 1, 9) == 1 and size_limit_for("sans_extension", 1, 9) == 1
    assert is_media_extension("x.y.WebM") and not is_media_extension("x.mp3.exe") and not is_media_extension("")


def test_long_timeout_only_for_media_and_gemini_pdf(monkeypatch):
    for name in ("API_ENGINE_PROVIDER", "API_ENGINE_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert needs_long_extraction("mp3") and needs_long_extraction("png")
    assert not needs_long_extraction("pdf") and not needs_long_extraction("txt")
    monkeypatch.setenv("API_ENGINE_PROVIDER", "gemini")
    assert not needs_long_extraction("pdf")  # pas de clé : pas d'OCR possible
    monkeypatch.setenv("API_ENGINE_KEY", "cle-de-test")
    assert needs_long_extraction("pdf") and not needs_long_extraction("docx")


# ------------------------------------------------------------------ via l'API HTTP


@pytest.fixture
def media_client(tmp_path):
    settings = Settings(
        _env_file=None, APP_ENV="test", DATABASE_URL=f"sqlite:///{(tmp_path / 'm.db').as_posix()}",
        SECRET_KEY="k" * 48, STORAGE_DIR=tmp_path / "storage", MAX_UPLOAD_MB=1, MAX_MEDIA_UPLOAD_MB=3,
        LOG_LEVEL="WARNING", CORS_ORIGINS="http://localhost:3000",
    )
    app = create_app(settings, create_tables=True)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def test_api_media_upload_limit_differs_from_document_limit(media_client, fake_processing):
    headers = auth(media_client)
    cid = make_course(media_client, headers)
    assert_error(upload(media_client, headers, cid, "gros.txt", b"a" * (2 * MB)), 413, "file_too_large")
    ok = upload(media_client, headers, cid, "cours.mp3", VALID["mp3"] + b"\x00" * (2 * MB), "audio/mpeg")
    assert ok.status_code == 201, ok.text
    assert ok.json()["mime_type"] == "audio/mpeg" and ok.json()["original_filename"] == "cours.mp3"
    assert_error(upload(media_client, headers, cid, "enorme.mp3", VALID["mp3"] + b"\x00" * (3 * MB), "audio/mpeg"),
                 413, "file_too_large")


def test_api_rejects_fake_media_and_accepts_real_signatures(client, alice, fake_processing):
    cid = make_course(client, alice)
    assert_error(upload(client, alice, cid, "faux.png", b"pas une image", "image/png"), 422, "invalid_file_content")
    assert_error(upload(client, alice, cid, "faux.mp4", b"MZ\x90\x00" * 8, "video/mp4"), 422, "invalid_file_content")
    for ext in ("png", "webp", "wav", "m4a", "mp4", "mov", "webm"):
        r = upload(client, alice, cid, f"ok.{ext}", VALID[ext], "application/octet-stream")
        assert r.status_code == 201, (ext, r.text)
    assert client.get(f"{API}/courses/{cid}/documents", headers=alice).json()["total"] == 7


def test_api_media_without_key_fails_clearly_never_invented(client, alice, monkeypatch):
    for name in ("API_ENGINE_PROVIDER", "API_ENGINE_KEY", "API_ENGINE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    cid = make_course(client, alice)
    r = upload(client, alice, cid, "cours.mp3", VALID["mp3"] + b"\x00" * 64, "audio/mpeg")
    assert r.status_code == 201, r.text
    doc = client.get(f"{API}/documents/{r.json()['id']}", headers=alice).json()
    assert doc["status"] == "failed" and doc["chunk_count"] == 0
    assert "indisponible" in doc["error_message"] and "gemini" in doc["error_message"].lower()

    r = upload(client, alice, cid, "photo.png", VALID["png"], "image/png")
    doc = client.get(f"{API}/documents/{r.json()['id']}", headers=alice).json()
    assert doc["status"] == "failed" and "OCR indisponible" in doc["error_message"]
