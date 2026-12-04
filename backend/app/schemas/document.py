from __future__ import annotations

from datetime import datetime
from typing import Literal

from app.schemas.common import ORMModel


class DocumentOut(ORMModel):
    id: str
    course_id: str
    original_filename: str
    extension: str
    mime_type: str
    size_bytes: int
    status: Literal["uploaded", "processing", "ready", "failed"]
    error_message: str | None
    page_count: int | None
    chunk_count: int
    warnings: list[str]
    created_at: datetime
    processed_at: datetime | None


class ChunkOut(ORMModel):
    id: str
    document_id: str
    chunk_index: int
    text: str
    page: int | None
    section: str | None
    char_count: int
