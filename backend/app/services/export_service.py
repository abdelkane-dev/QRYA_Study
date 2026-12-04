"""Export d'une génération : csv, anki (texte tabulé importable), json."""
from __future__ import annotations

import csv
import io
import json
import re

from app.core.errors import ConflictError
from app.models import Generation
from app.services.generation_service import parse_items

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(value) -> str:
    """Neutralise l'injection de formules (CSV injection) dans les tableurs."""
    if value is None:
        return ""
    if isinstance(value, bool):
        value = "true" if value else "false"
    text = value if isinstance(value, str) else str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def _anki_field(text: str) -> str:
    """Champ Anki sur une ligne, neutralisé comme le CSV (= + - @ tab CR en tête -> préfixe ')."""
    raw = text or ""
    if raw.startswith(_FORMULA_START):
        raw = "'" + raw
    field = re.sub(r"[\t\r\n]+", " ", raw).strip()
    return "'" + field if field.startswith(_FORMULA_START) else field  # ex. « \n=1+1 » une fois nettoyé


def _front_back(item) -> tuple[str, str]:
    if item.type == "flashcard":
        return item.front, item.back
    if item.type == "mcq":
        opts = " | ".join(item.options)
        return f"{item.question} ({opts})", f"{' ; '.join(item.correct_answers)} — {item.explanation}"
    if item.type == "true_false":
        return item.statement, f"{'Vrai' if item.correct_answer else 'Faux'} — {item.explanation}"
    if item.type == "open":
        return item.question, item.expected_answer
    return item.heading, item.content


def safe_filename(gen: Generation, ext: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", gen.title).strip("_")[:60] or "generation"
    return f"{stem}.{ext}"


def export(gen: Generation, fmt: str) -> tuple[str, str]:
    """Renvoie (contenu, media_type)."""
    if gen.status != "completed":
        raise ConflictError("Impossible d'exporter une génération échouée.", code="generation_failed")
    items = [item for _, item in parse_items(gen)]

    if fmt == "json":
        payload = {
            "title": gen.title, "item_type": gen.item_type, "engine": gen.engine, "model": gen.model,
            "difficulty": gen.difficulty, "language": gen.language, "created_at": gen.created_at.isoformat(),
            "items": [i.model_dump(mode="json") for i in items],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2), "application/json"

    if fmt == "anki":
        lines = ["#separator:tab", "#html:false", "#tags column:3"]
        tag = f"qrya {gen.item_type}"
        for item in items:
            front, back = _front_back(item)
            lines.append(f"{_anki_field(front)}\t{_anki_field(back)}\t{tag}")
        return "\n".join(lines) + "\n", "text/plain; charset=utf-8"

    # csv
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["position", "type", "question_or_front", "options", "answer_or_back", "explanation",
                "difficulty", "source_page"])
    for pos, item in enumerate(items, start=1):
        front, back = _front_back(item)
        options = " | ".join(item.options) if item.type == "mcq" else ""
        answer = {"mcq": " ; ".join(getattr(item, "correct_answers", []) or []), "true_false": getattr(item, "correct_answer", None),
                  "open": getattr(item, "expected_answer", None)}.get(item.type, back)
        question = front if item.type != "mcq" else item.question
        page = item.source.page if item.source else None
        w.writerow([_cell(v) for v in (pos, item.type, question, options, answer, item.explanation,
                                       item.difficulty.value, page)])
    return "﻿" + buf.getvalue(), "text/csv; charset=utf-8"
