"""FAUX MOTEUR ET FAUX TRAITEMENT — UTILISÉS UNIQUEMENT DANS LES TESTS.

Ces objets ne sont jamais importés par le code applicatif : ils remplacent, le temps d'un
test, les intégrations de `app.services.integrations` pour tester le backend de façon
déterministe sans réseau ni modèle entraîné.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.contracts.generation import (
    EngineError,
    FlashcardItem,
    GenerationRequest,
    GenerationResult,
    McqItem,
    OpenItem,
    SourceRef,
    SummaryItem,
    TrueFalseItem,
)

FAKE_MODEL = "fake-test-engine (tests uniquement)"


# --- Faux traitement de documents -------------------------------------------------------

@dataclass
class FakeChunk:
    index: int
    text: str
    page: int | None = None
    section: str | None = None


@dataclass
class FakeProcessed:
    chunks: list[FakeChunk]
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)


def fake_process_file(path, extension, document_id):
    """Découpe le fichier texte par paragraphes (lignes vides). Tests uniquement."""
    text = path.read_bytes().decode("utf-8", errors="replace")
    parts = [p.strip() for p in text.split("\n\n") if p.strip()]
    return FakeProcessed(chunks=[FakeChunk(index=i, text=p, page=1, section=f"S{i}") for i, p in enumerate(parts)],
                         page_count=1, warnings=["traitement factice de test"])


# --- Faux moteurs ---------------------------------------------------------------------

class FakeTestEngine:
    """Moteur déterministe : un item par passage, sources réelles. TESTS UNIQUEMENT."""

    def __init__(self, name: str = "custom"):
        self.name = name
        self.model = FAKE_MODEL
        self.calls: list[GenerationRequest] = []

    def is_available(self) -> tuple[bool, str]:
        return True, ""

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.calls.append(request)
        items = []
        for i, ch in enumerate(request.chunks[: request.count]):
            words = ch.text.split()
            key = words[0].strip(".,;:") if words else f"mot{i}"
            src = SourceRef(document_id=ch.document_id, chunk_id=ch.chunk_id, page=ch.page, quote=" ".join(words[:3]))
            t = request.item_type.value
            if t == "mcq":
                items.append(McqItem(question=f"{ch.text[:80]} — quel est le premier mot ?",
                                     options=[key, f"autre{i}a", f"autre{i}b", f"autre{i}c"], correct_answer=key,
                                     explanation=f"La bonne réponse est {key}.", source=src))
            elif t == "true_false":
                items.append(TrueFalseItem(statement=f"{ch.text[:80]} commence par {key}",
                                           correct_answer=True, explanation="Oui, c'est écrit dans le passage.",
                                           source=src))
            elif t == "open":
                items.append(OpenItem(question=f"Résumez : {ch.text[:80]}", expected_answer=ch.text[:200],
                                      key_points=[key], explanation="Voir le passage.", source=src))
            elif t == "flashcard":
                items.append(FlashcardItem(front=f"=SOMME(A1) {ch.text[:60]}", back=key,
                                           explanation="Définition du passage.", source=src))
            else:
                items.append(SummaryItem(heading=f"Partie {i}: {key}", content=ch.text[:300],
                                         explanation="Synthèse du passage.", source=src))
        return GenerationResult(title=request.title, items=items, engine="custom", model=self.model)


class FailingEngine(FakeTestEngine):
    def __init__(self, code: str = "timeout", message: str = "Délai dépassé (faux moteur de test)."):
        super().__init__()
        self.code, self.message = code, message

    def generate(self, request):
        raise EngineError(self.message, code=self.code)


class UnavailableEngine(FakeTestEngine):
    def is_available(self):
        return False, "checkpoint absent (faux moteur de test)"


class WrongTypeEngine(FakeTestEngine):
    """Renvoie des flashcards alors qu'on demande un QCM : la validation doit les rejeter."""

    def generate(self, request):
        req = request.model_copy(update={"item_type": request.item_type.__class__("flashcard")})
        return super().generate(req)


class CrashingEngine(FakeTestEngine):
    def generate(self, request):
        raise RuntimeError("bug interne avec chemin C:\\secret\\path")
