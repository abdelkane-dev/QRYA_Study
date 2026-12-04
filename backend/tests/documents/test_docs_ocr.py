import pytest

from app.documents import ocr
from app.documents.errors import ExtractionError


def test_require_ocr_raises_when_nothing_installed(monkeypatch):
    monkeypatch.setattr(ocr, "get_default_ocr_engine", lambda: None)
    with pytest.raises(ExtractionError) as e:
        ocr.require_ocr()
    assert e.value.code == "ocr_unavailable"


def test_require_ocr_returns_given_engine():
    class E:
        name = "e"

        def is_available(self):
            return True

        def image_to_text(self, b, language="x"):
            return "t"

    assert ocr.require_ocr(E()).name == "e"
    assert isinstance(E(), ocr.OcrEngine)


def test_transcription_unavailable():
    # Sans clé Gemini (environnement vidé par la fixture autouse) : aucun transcripteur.
    assert ocr.get_default_transcriber() is None
    with pytest.raises(ExtractionError) as e:
        ocr.require_transcriber()
    assert e.value.code == "transcription_unavailable"


def test_default_engine_probe_does_not_crash():
    # Renvoie un moteur ou None selon l'environnement, sans lever.
    engine = ocr.get_default_ocr_engine()
    assert engine is None or engine.is_available()
