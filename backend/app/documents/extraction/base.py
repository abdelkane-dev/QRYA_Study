"""Types communs de l'extraction."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ExtractedPage:
    """Unité de texte extraite. `page` est 1-based (PDF page, PPTX diapo) ou None (TXT/DOCX)."""

    page: int | None
    text: str
    section: str | None = None


@dataclass
class ExtractedDocument:
    pages: list[ExtractedPage]
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def warnings(self) -> list[str]:
        return list(self.metadata.get("warnings", []))

    def add_warning(self, message: str) -> None:
        self.metadata.setdefault("warnings", []).append(message)

    @property
    def total_chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


@dataclass(frozen=True)
class ExtractionLimits:
    """Limites de sécurité (valeurs par défaut raisonnables, surchargeables)."""

    max_file_bytes: int = 50 * 1024 * 1024
    max_pages: int = 500
    max_text_chars: int = 5_000_000
