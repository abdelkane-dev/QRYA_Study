"""OCR et transcription : interfaces + implémentations optionnelles.

Honnêteté : aucun texte n'est jamais inventé. Si aucun moteur n'est installé, on lève
``ExtractionError(code="ocr_unavailable")`` (ou ``"transcription_unavailable"``).

- OCR : Gemini (``gemini_media.GeminiMediaEngine``, si ``API_ENGINE_PROVIDER=gemini`` + clé + modèle),
  sinon ``pytesseract`` (nécessite aussi le binaire Tesseract) ou ``rapidocr_onnxruntime``
  (dépendances optionnelles, PAS dans requirements-docs.txt).
- Audio/vidéo : Gemini uniquement (même moteur). ``get_default_transcriber()`` renvoie ``None`` tant
  que Gemini n'est pas configuré, et ``require_transcriber()`` lève alors une erreur explicite.
"""
from __future__ import annotations

import io
from typing import Protocol, runtime_checkable

from .errors import ExtractionError


@runtime_checkable
class OcrEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def image_to_text(self, image_bytes: bytes, language: str = "fra+eng") -> str:
        """Texte reconnu dans une image (PNG/JPEG...). Lève ExtractionError en cas d'échec."""
        ...


@runtime_checkable
class Transcriber(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def transcribe(self, media_path: str, language: str | None = None) -> str:
        """Transcription d'un fichier audio/vidéo. Lève ExtractionError en cas d'échec."""
        ...


class PytesseractEngine:
    name = "pytesseract"

    def is_available(self) -> bool:
        try:
            import pytesseract  # type: ignore

            pytesseract.get_tesseract_version()
            return True
        except Exception:
            return False

    def image_to_text(self, image_bytes: bytes, language: str = "fra+eng") -> str:
        try:
            import pytesseract  # type: ignore
            from PIL import Image  # type: ignore

            with Image.open(io.BytesIO(image_bytes)) as img:
                return pytesseract.image_to_string(img, lang=language)
        except Exception as exc:
            raise ExtractionError(f"Échec de l'OCR (pytesseract) : {exc}", "ocr_failed") from exc


class RapidOcrEngine:
    name = "rapidocr"

    def __init__(self) -> None:
        self._engine = None

    def is_available(self) -> bool:
        try:
            import rapidocr_onnxruntime  # type: ignore  # noqa: F401

            return True
        except Exception:
            return False

    def image_to_text(self, image_bytes: bytes, language: str = "fra+eng") -> str:
        try:
            if self._engine is None:
                from rapidocr_onnxruntime import RapidOCR  # type: ignore

                self._engine = RapidOCR()
            result, _ = self._engine(image_bytes)
            return "\n".join(line[1] for line in (result or []))
        except Exception as exc:
            raise ExtractionError(f"Échec de l'OCR (RapidOCR) : {exc}", "ocr_failed") from exc


def _gemini_engine():
    """Moteur Gemini configuré, sinon None (aussi si httpx/le moteur API sont absents)."""
    try:
        from .gemini_media import default_media_engine

        return default_media_engine()
    except Exception:  # noqa: BLE001 - un moteur optionnel ne doit jamais faire échouer le pipeline
        return None


def get_default_ocr_engine() -> OcrEngine | None:
    """Premier moteur OCR réellement utilisable (Gemini d'abord), sinon None."""
    gemini = _gemini_engine()
    if gemini is not None:
        return gemini
    for engine in (PytesseractEngine(), RapidOcrEngine()):
        if engine.is_available():
            return engine
    return None


def require_ocr(engine: OcrEngine | None = None) -> OcrEngine:
    engine = engine or get_default_ocr_engine()
    if engine is None or not engine.is_available():
        raise ExtractionError(
            "OCR indisponible : aucun moteur n'est configuré. Renseignez API_ENGINE_PROVIDER=gemini, "
            "API_ENGINE_KEY et API_ENGINE_MODEL dans .env (ou installez pytesseract + Tesseract, ou "
            "rapidocr_onnxruntime). Les images et PDF scannés ne peuvent pas être lus.",
            "ocr_unavailable",
        )
    return engine


def get_default_transcriber() -> Transcriber | None:
    """Transcripteur Gemini s'il est configuré, sinon None (jamais de texte simulé)."""
    return _gemini_engine()


def require_transcriber(transcriber: Transcriber | None = None) -> Transcriber:
    transcriber = transcriber or get_default_transcriber()
    if transcriber is None or not transcriber.is_available():
        raise ExtractionError(
            "Transcription audio/vidéo indisponible : aucun moteur n'est configuré. Renseignez "
            "API_ENGINE_PROVIDER=gemini, API_ENGINE_KEY et API_ENGINE_MODEL dans .env.",
            "transcription_unavailable",
        )
    return transcriber
