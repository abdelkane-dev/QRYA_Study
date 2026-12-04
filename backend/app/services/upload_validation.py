"""Validation des fichiers importés : extension, taille, signature (magic bytes), nom nettoyé.

Le type MIME annoncé par le client n'est jamais cru : le type est déduit du contenu.
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

from app.core.errors import AppError

ALLOWED_EXTENSIONS = {
    "pdf": "application/pdf",
    "txt": "text/plain",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    # Médias (lus par Gemini : OCR pour les images, transcription pour l'audio/la vidéo)
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
}
# Catégorie « média » : limite de taille distincte (MAX_MEDIA_UPLOAD_MB) de celle des documents (MAX_UPLOAD_MB).
MEDIA_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "webp", "mp3", "wav", "m4a", "mp4", "mov", "webm"})
_OOXML_MARKERS = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml"}
_MAX_ZIP_ENTRIES = 10_000
# Anti « bombe de décompression » : python-docx/python-pptx chargent le XML en mémoire.
_MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024  # total décompressé déclaré
_MAX_ZIP_ENTRY = 50 * 1024 * 1024         # par entrée
_MAX_ZIP_RATIO = 30                       # décompressé / compressé (archive entière)
_SAFE_CHARS = re.compile(r"[^\w.\- ()]+", re.UNICODE)


class UploadRejected(AppError):
    status_code = 422
    code = "invalid_file"


@dataclass(frozen=True)
class ValidatedFile:
    filename: str
    extension: str
    mime_type: str


def sanitize_filename(raw: str | None) -> str:
    """Nom affichable sûr : pas de chemin, pas de caractères de contrôle, longueur bornée."""
    if not raw:
        raise UploadRejected("Nom de fichier manquant.", code="invalid_filename")
    name = unicodedata.normalize("NFKC", raw)
    name = name.replace("\\", "/").split("/")[-1]  # retire tout chemin (C:\..., ../, /etc/...)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = _SAFE_CHARS.sub("_", name).strip(" .")
    name = re.sub(r"_+", "_", name)
    if not name or "." not in name:
        raise UploadRejected("Nom de fichier invalide ou sans extension.", code="invalid_filename")
    stem, ext = name.rsplit(".", 1)
    stem = stem[:150].strip(" .") or "document"
    return f"{stem}.{ext.lower()[:10]}"


def _check_txt(data: bytes) -> None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            data.decode("utf-16")
            return
        except UnicodeDecodeError:
            pass
        raise UploadRejected("Fichier texte illisible.", code="invalid_file_content")
    if b"\x00" in data:
        raise UploadRejected("Le fichier .txt contient des données binaires.", code="invalid_file_content")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            data.decode(enc)
            return
        except UnicodeDecodeError:
            continue
    raise UploadRejected("Encodage du fichier texte non reconnu (UTF-8 attendu).", code="invalid_file_content")


def _check_media(data: bytes, ext: str) -> None:
    """Signature (magic bytes) du média. Le contenu réel doit correspondre à l'extension annoncée."""
    head = data[:64]
    ok: bool
    if ext == "png":
        ok = data.startswith(b"\x89PNG\r\n\x1a\n")
    elif ext in ("jpg", "jpeg"):
        ok = data.startswith(b"\xff\xd8\xff")
    elif ext == "webp":
        ok = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    elif ext == "wav":
        ok = data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    elif ext == "mp3":
        # étiquette ID3 ou trame MPEG audio (11 bits de synchronisation à 1)
        ok = data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)
    elif ext in ("mp4", "m4a"):
        ok = data[4:8] == b"ftyp"
    elif ext == "mov":  # QuickTime : « ftyp » (moderne) ou premier « atome » historique
        ok = data[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")
    elif ext == "webm":  # EBML + DocType « webm » (un .mkv a « matroska »)
        ok = head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head
    else:  # pragma: no cover - ext vient de ALLOWED_EXTENSIONS
        ok = False
    if not ok:
        raise UploadRejected(f"Le contenu ne correspond pas à un fichier .{ext}.", code="invalid_file_content")


def is_media_extension(raw_filename: str | None) -> bool:
    """Vrai si le nom (non fiable) se termine par une extension média. Ne lève jamais."""
    if not raw_filename or "." not in raw_filename:
        return False
    return raw_filename.rsplit(".", 1)[1].strip().lower() in MEDIA_EXTENSIONS


def size_limit_for(raw_filename: str | None, max_bytes: int, max_media_bytes: int | None) -> int:
    """Limite de taille applicable à ce nom de fichier (documents : max_bytes ; médias : max_media_bytes)."""
    if max_media_bytes is not None and is_media_extension(raw_filename):
        return max_media_bytes
    return max_bytes


def _check_ooxml(data: bytes, ext: str) -> None:
    if not data.startswith(b"PK\x03\x04"):
        raise UploadRejected(f"Le contenu ne correspond pas à un fichier .{ext}.", code="invalid_file_content")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                raise UploadRejected("Archive Office trop complexe.", code="invalid_file_content")
            total = sum(i.file_size for i in infos)
            if (total > _MAX_ZIP_UNCOMPRESSED or total > max(len(data), 1) * _MAX_ZIP_RATIO
                    or any(i.file_size > _MAX_ZIP_ENTRY for i in infos)):
                raise UploadRejected(
                    "Archive Office suspecte ou trop volumineuse une fois décompressée "
                    f"(maximum {_MAX_ZIP_UNCOMPRESSED // (1024 * 1024)} Mo, taux de compression {_MAX_ZIP_RATIO}).",
                    code="invalid_file_content")
            names = {i.filename for i in infos}
    except zipfile.BadZipFile:
        raise UploadRejected(f"Fichier .{ext} corrompu.", code="invalid_file_content")
    if "[Content_Types].xml" not in names or _OOXML_MARKERS[ext] not in names:
        raise UploadRejected(f"Le contenu ne correspond pas à un fichier .{ext}.", code="invalid_file_content")


def validate_upload(raw_filename: str | None, data: bytes, max_bytes: int,
                    max_media_bytes: int | None = None) -> ValidatedFile:
    """`max_bytes` : limite des documents ; `max_media_bytes` : limite des médias (défaut : `max_bytes`)."""
    filename = sanitize_filename(raw_filename)
    ext = filename.rsplit(".", 1)[1]
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected("Extension non autorisée (pdf, txt, docx, pptx, png, jpg, jpeg, webp, "
                             "mp3, wav, m4a, mp4, mov, webm uniquement).",
                             code="unsupported_file_type", status_code=415)
    if not data:
        raise UploadRejected("Le fichier est vide.", code="empty_file")
    limit = max_media_bytes if (max_media_bytes is not None and ext in MEDIA_EXTENSIONS) else max_bytes
    if len(data) > limit:
        raise UploadRejected(f"Fichier trop volumineux (max {limit // (1024 * 1024)} Mo pour ce type de fichier).",
                             code="file_too_large", status_code=413)
    if ext == "pdf":
        if not data[:1024].lstrip(b"\xef\xbb\xbf\r\n\t ").startswith(b"%PDF-"):
            raise UploadRejected("Le contenu ne correspond pas à un PDF.", code="invalid_file_content")
    elif ext == "txt":
        _check_txt(data)
    elif ext in MEDIA_EXTENSIONS:
        _check_media(data, ext)
    else:
        _check_ooxml(data, ext)
    return ValidatedFile(filename=filename, extension=ext, mime_type=ALLOWED_EXTENSIONS[ext])
