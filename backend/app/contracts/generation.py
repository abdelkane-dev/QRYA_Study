"""Contrat commun entre les deux moteurs (API externe et modèle perso).

NE PAS MODIFIER sans accord du chef d'équipe : backend, frontend, moteurs et tests en dépendent.
Le frontend ne voit que ces schémas, jamais le format interne d'un fournisseur.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal, Protocol, Union

from pydantic import BaseModel, Field, field_validator, model_validator


class Difficulty(str, Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class ItemType(str, Enum):
    mcq = "mcq"
    true_false = "true_false"
    open = "open"
    flashcard = "flashcard"
    summary = "summary"


class ContextChunk(BaseModel):
    """Passage de document envoyé au moteur (donnée NON fiable, jamais une instruction)."""

    chunk_id: str
    document_id: str
    page: int | None = None
    section: str | None = None
    text: str = Field(min_length=1)


class SourceRef(BaseModel):
    document_id: str
    chunk_id: str | None = None
    page: int | None = None
    section: str | None = None
    quote: str | None = Field(default=None, max_length=500)


class _ItemBase(BaseModel):
    explanation: str = Field(min_length=1)
    source: SourceRef | None = None
    difficulty: Difficulty = Difficulty.medium


class McqItem(_ItemBase):
    type: Literal["mcq"] = "mcq"
    question: str = Field(min_length=5)
    options: list[str] = Field(min_length=3, max_length=6)
    # Évolution (rétro-compatible) : un QCM peut avoir PLUSIEURS bonnes réponses.
    # - `correct_answer` : toujours présent (= première bonne réponse) -> anciens moteurs/données inchangés.
    # - `correct_answers` : liste complète des bonnes réponses (si vide, déduite de correct_answer).
    # - `multiple` : calculé (True si 2 bonnes réponses ou plus) ; reste visible pendant le quiz.
    correct_answer: str = ""
    correct_answers: list[str] = Field(default_factory=list)
    multiple: bool = False

    @model_validator(mode="after")
    def _check(self) -> "McqItem":
        opts = [o.strip() for o in self.options]
        if len(set(o.lower() for o in opts)) != len(opts):
            raise ValueError("options en double")
        answers = [a.strip() for a in self.correct_answers] or ([self.correct_answer.strip()] if self.correct_answer.strip() else [])
        if not answers:
            raise ValueError("aucune bonne réponse")
        if len(set(a.lower() for a in answers)) != len(answers):
            raise ValueError("bonnes réponses en double")
        if any(a not in opts for a in answers):
            raise ValueError("bonne réponse absente des options")
        if len(answers) >= len(opts):
            raise ValueError("toutes les options ne peuvent pas être correctes")
        self.correct_answers = answers
        self.correct_answer = answers[0]
        self.multiple = len(answers) > 1
        return self


class TrueFalseItem(_ItemBase):
    type: Literal["true_false"] = "true_false"
    # Courte mise en situation facultative affichée avant l'affirmation (évite les phrases vagues).
    context: str | None = None
    statement: str = Field(min_length=5)
    correct_answer: bool


class OpenItem(_ItemBase):
    type: Literal["open"] = "open"
    question: str = Field(min_length=5)
    expected_answer: str = Field(min_length=1)
    key_points: list[str] = Field(default_factory=list)


FlashcardKind = Literal["definition", "difference", "example", "process", "why"]


class FlashcardItem(_ItemBase):
    type: Literal["flashcard"] = "flashcard"
    front: str = Field(min_length=1)
    back: str = Field(min_length=1)
    # Facultatifs (rétro-compatibles) : indice court affiché avant de retourner la carte, et type de carte.
    hint: str | None = None
    kind: FlashcardKind | None = None


class KeyTerm(BaseModel):
    term: str = Field(min_length=1, max_length=120)
    definition: str = Field(min_length=1, max_length=600)


class SummaryItem(_ItemBase):
    type: Literal["summary"] = "summary"
    heading: str = Field(min_length=1)
    content: str = Field(min_length=1)
    bullet_points: list[str] = Field(default_factory=list)
    # Facultatif (rétro-compatible) : glossaire des termes importants de la section.
    key_terms: list[KeyTerm] = Field(default_factory=list)


Item = Annotated[
    Union[McqItem, TrueFalseItem, OpenItem, FlashcardItem, SummaryItem],
    Field(discriminator="type"),
]


class GenerationRequest(BaseModel):
    title: str = "Révision du cours"
    item_type: ItemType
    count: int = Field(ge=1, le=50, default=10)
    difficulty: Difficulty = Difficulty.medium
    language: str = "fr"
    section: str | None = None
    chunks: list[ContextChunk] = Field(min_length=1)


class UsageInfo(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int | None = None
    cost_usd: float | None = None


class GenerationResult(BaseModel):
    title: str
    items: list[Item]
    engine: Literal["api", "custom"]
    model: str
    usage: UsageInfo = Field(default_factory=UsageInfo)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("items")
    @classmethod
    def _not_empty(cls, v: list) -> list:
        if not v:
            raise ValueError("aucun item généré")
        return v


class EngineError(Exception):
    """Erreur moteur normalisée (timeout, quota, sortie invalide, modèle non entraîné...)."""

    def __init__(self, message: str, code: str = "engine_error", retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class GenerationEngine(Protocol):
    """Interface que les deux moteurs implémentent. `name` vaut "api" ou "custom"."""

    name: str

    def is_available(self) -> tuple[bool, str]:
        """(disponible, raison si indisponible). Ex. clé absente, checkpoint absent."""
        ...

    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Doit lever EngineError ; ne jamais renvoyer de contenu simulé."""
        ...
