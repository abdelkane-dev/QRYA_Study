"""Extraction JSON robuste et conversion vers GenerationResult (engine="api")."""
from __future__ import annotations

import json
import re
from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.contracts.generation import (
    EngineError,
    GenerationRequest,
    GenerationResult,
    Item,
    ItemType,
    UsageInfo,
)

_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
_ITEM_ADAPTER: TypeAdapter = TypeAdapter(Item)
_LETTERS = "ABCDEF"


def extract_json(text: str) -> Any:
    """Extrait le premier objet/tableau JSON d'une réponse de modèle.

    Gère les balises ```json, le texte autour, et signale clairement un JSON partiel/tronqué.
    """
    if not text or not text.strip():
        raise EngineError("Le modèle a renvoyé une réponse vide.", code="invalid_output")

    candidates: list[str] = []
    for m in _FENCE_RE.finditer(text):
        candidates.append(m.group(1).strip())
    candidates.append(text.strip())

    decoder = json.JSONDecoder()
    last_error: json.JSONDecodeError | None = None
    for cand in candidates:
        for start_char in ("{", "["):
            idx = cand.find(start_char)
            if idx == -1:
                continue
            try:
                value, _ = decoder.raw_decode(cand[idx:])
                if isinstance(value, (dict, list)):
                    return value
            except json.JSONDecodeError as exc:
                last_error = exc
    if last_error is not None:
        raise EngineError(
            "Le JSON renvoyé par le modèle est invalide ou incomplet (réponse probablement tronquée).",
            code="invalid_output",
        )
    raise EngineError("Aucun JSON trouvé dans la réponse du modèle.", code="invalid_output")


def _coerce_bool(value: Any) -> Any:
    if isinstance(value, str):
        v = value.strip().lower()
        if v in {"vrai", "true", "oui", "yes"}:
            return True
        if v in {"faux", "false", "non", "no"}:
            return False
    return value


def _normalize_item(raw: Any, request: GenerationRequest, chunk_map: dict[str, Any]) -> dict | None:
    if not isinstance(raw, dict):
        return None
    item = dict(raw)
    item["type"] = request.item_type.value  # on impose le type demandé
    item.setdefault("difficulty", request.difficulty.value)
    if item.get("difficulty") not in ("easy", "medium", "hard"):
        item["difficulty"] = request.difficulty.value

    if request.item_type == ItemType.mcq:
        opts = item.get("options")

        def _to_text(a: Any) -> Any:
            if not isinstance(a, str) or not isinstance(opts, list):
                return a
            stripped = a.strip()
            if stripped not in [str(o).strip() for o in opts] and len(stripped) == 1 and stripped.upper() in _LETTERS:
                i = _LETTERS.index(stripped.upper())
                if i < len(opts):
                    return str(opts[i]).strip()  # « B » -> texte de l'option B
            return stripped

        multi = item.get("correct_answers")
        if isinstance(multi, list) and multi:
            item["correct_answers"] = [_to_text(a) for a in multi]
            item.pop("correct_answer", None)  # le contrat la recalcule (première bonne réponse)
        else:
            item.pop("correct_answers", None)
            item["correct_answer"] = _to_text(item.get("correct_answer"))
        item.pop("multiple", None)  # champ calculé : jamais fait confiance au modèle
        if isinstance(opts, list):
            item["options"] = [str(o).strip() for o in opts]
    elif request.item_type == ItemType.true_false:
        item["correct_answer"] = _coerce_bool(item.get("correct_answer"))
    elif request.item_type == ItemType.flashcard:
        # Champs facultatifs : une valeur mal formée est retirée (la carte reste valide).
        if item.get("kind") not in ("definition", "difference", "example", "process", "why"):
            item.pop("kind", None)
        hint = item.get("hint")
        if not isinstance(hint, str) or not hint.strip():
            item.pop("hint", None)
        else:
            item["hint"] = hint.strip()[:200]
    elif request.item_type == ItemType.summary:
        terms = item.get("key_terms")
        clean = []
        if isinstance(terms, list):
            for t in terms[:8]:
                if isinstance(t, dict) and isinstance(t.get("term"), str) and isinstance(t.get("definition"), str) \
                        and t["term"].strip() and t["definition"].strip():
                    clean.append({"term": t["term"].strip()[:120], "definition": t["definition"].strip()[:600]})
        item["key_terms"] = clean

    src = item.get("source")
    if isinstance(src, dict):
        src = dict(src)
        chunk = chunk_map.get(str(src.get("chunk_id"))) if src.get("chunk_id") is not None else None
        if chunk is not None and not src.get("document_id"):
            src["document_id"] = chunk.document_id  # déduit de NOS données, pas inventé
        if isinstance(src.get("page"), str) and src["page"].strip().isdigit():
            src["page"] = int(src["page"])
        if isinstance(src.get("quote"), str):
            src["quote"] = src["quote"][:500]
        if not src.get("document_id"):
            src = None
        item["source"] = src
    else:
        item["source"] = None
    return item


def parse_items(text: str, request: GenerationRequest) -> tuple[str, list[Item], list[str]]:
    """Texte brut du modèle -> (titre, items valides, warnings). Lève invalid_output si rien d'exploitable."""
    payload = extract_json(text)
    if isinstance(payload, dict):
        raw_items = payload.get("items")
        title = payload.get("title")
    else:
        raw_items, title = payload, None
    if not isinstance(raw_items, list):
        raise EngineError("Le JSON du modèle ne contient pas de liste « items ».", code="invalid_output")

    chunk_map = {c.chunk_id: c for c in request.chunks}
    items: list[Item] = []
    warnings: list[str] = []
    for i, raw in enumerate(raw_items, start=1):
        normalized = _normalize_item(raw, request, chunk_map)
        if normalized is None:
            warnings.append(f"Élément {i} ignoré : format invalide.")
            continue
        try:
            items.append(_ITEM_ADAPTER.validate_python(normalized))
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first.get("loc", ()) if p != request.item_type.value)
            warnings.append(f"Élément {i} ignoré : champ « {where or 'item'} » invalide.")
    if not items:
        raise EngineError("Aucun élément valide dans la réponse du modèle.", code="invalid_output")
    return (title.strip() if isinstance(title, str) and title.strip() else request.title), items, warnings


def estimate_cost(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    price_in_per_mtok: float | None,
    price_out_per_mtok: float | None,
) -> float | None:
    """Coût en USD si les deux tarifs sont configurés et les tokens connus ; sinon None (jamais deviné)."""
    if prompt_tokens is None or completion_tokens is None or price_in_per_mtok is None or price_out_per_mtok is None:
        return None
    return round((prompt_tokens * price_in_per_mtok + completion_tokens * price_out_per_mtok) / 1_000_000, 6)


def build_result(
    text: str,
    request: GenerationRequest,
    model: str,
    usage: UsageInfo | None = None,
) -> GenerationResult:
    title, items, warnings = parse_items(text, request)
    return GenerationResult(
        title=title,
        items=items,
        engine="api",
        model=model,
        usage=usage or UsageInfo(),
        warnings=warnings,
    )
