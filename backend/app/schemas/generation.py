from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.contracts.generation import Difficulty, ItemType

_LANG_RE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")


class GenerationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: str = Field(min_length=1, max_length=36)
    document_ids: list[str] = Field(min_length=1, max_length=20)
    item_type: ItemType
    count: int = Field(default=10, ge=1, le=50)
    difficulty: Difficulty = Difficulty.medium
    engine: Literal["api", "custom"]
    section: str | None = Field(default=None, max_length=200)
    language: str = Field(default="fr", max_length=10)
    title: str | None = Field(default=None, max_length=200)

    @field_validator("document_ids")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("document_ids en double")
        if any(not d or len(d) > 36 for d in v):
            raise ValueError("identifiant de document invalide")
        return v

    @field_validator("language")
    @classmethod
    def _lang(cls, v: str) -> str:
        if not _LANG_RE.fullmatch(v):
            raise ValueError("code langue invalide (ex. fr, en, fr-FR)")
        return v

    @field_validator("section", "title")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())
        return v or None


class EngineStatusOut(BaseModel):
    name: str
    available: bool
    reason: str | None = None
    model: str | None = None


class GenerationSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    course_id: str
    title: str
    item_type: str
    count_requested: int
    item_count: int
    difficulty: str
    engine: str
    model: str | None
    language: str
    section: str | None
    document_ids: list[str]
    status: Literal["completed", "failed"]
    error_code: str | None
    error_message: str | None
    usage: dict[str, Any]
    warnings: list[str]
    created_at: datetime


class GenerationOut(GenerationSummaryOut):
    # Chaque item = item du contrat (app/contracts/generation.py) + `id` et `position`.
    items: list[dict[str, Any]] = Field(default_factory=list)
