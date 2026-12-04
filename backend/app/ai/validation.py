"""Validation commune des résultats de génération (moteurs api ET custom).

validate_result(result, request) -> GenerationResult nettoyé, ou EngineError(code="invalid_output").

Contrôles : schéma, type attendu, réponse correcte dans les options, cohérence réponse/explication
(heuristique simple), doublons, sources réelles (document/chunk/page/citation présents dans
request.chunks), nombre d'items cohérent avec `count`. Les corrections sont tracées dans `warnings`.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from pydantic import TypeAdapter, ValidationError

from app.contracts.generation import (
    EngineError,
    FlashcardItem,
    GenerationRequest,
    GenerationResult,
    Item,
    McqItem,
    OpenItem,
    SourceRef,
    TrueFalseItem,
)

_ITEMS_ADAPTER: TypeAdapter = TypeAdapter(list[Item])
_NEG_WORDS = {"faux", "false", "incorrect", "inexact", "non", "erronee", "erreur"}
_POS_WORDS = {"vrai", "true", "correct", "exact", "oui"}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def key_text(item: Item) -> str:
    if isinstance(item, (McqItem, OpenItem)):
        return item.question
    if isinstance(item, TrueFalseItem):
        return item.statement
    if isinstance(item, FlashcardItem):
        return item.front
    return item.heading  # summary


def _similar(a: str, b: str, threshold: float) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    if SequenceMatcher(None, a, b).ratio() >= threshold:
        return True
    ta, tb = set(a.split()), set(b.split())
    return len(ta) >= 3 and len(tb) >= 3 and len(ta & tb) / len(ta | tb) >= threshold


def _contains_phrase(haystack_norm: str, needle_norm: str) -> bool:
    return bool(needle_norm) and f" {needle_norm} " in f" {haystack_norm} "


def _check_consistency(item: Item) -> str | None:
    """Renvoie un message si la réponse et l'explication se contredisent clairement."""
    expl = _norm(item.explanation)
    if isinstance(item, TrueFalseItem):
        first = expl.split(" ", 1)[0] if expl else ""
        if item.correct_answer and first in _NEG_WORDS:
            return "l'explication commence par une négation alors que la réponse est « vrai »"
        if not item.correct_answer and first in _POS_WORDS:
            return "l'explication commence par une confirmation alors que la réponse est « faux »"
    elif isinstance(item, McqItem):
        corrects = {_norm(a) for a in item.correct_answers}
        others = [_norm(o) for o in item.options if _norm(o) not in corrects]
        mentions_correct = any(_contains_phrase(expl, c) for c in corrects)
        mentions_other = any(len(o) >= 4 and _contains_phrase(expl, o) for o in others)
        if mentions_other and not mentions_correct:
            return "l'explication cite une option fausse mais jamais la bonne réponse"
    return None


class _SourceIndex:
    def __init__(self, request: GenerationRequest):
        self.chunks = {c.chunk_id: c for c in request.chunks}
        self.by_doc: dict[str, list] = {}
        for c in request.chunks:
            self.by_doc.setdefault(c.document_id, []).append(c)

    def check(self, src: SourceRef) -> tuple[SourceRef | None, list[str]]:
        """Renvoie (source nettoyée ou None, messages). Retire ce qui est inventé."""
        notes: list[str] = []
        chunk = None
        if src.chunk_id is not None:
            chunk = self.chunks.get(src.chunk_id)
            if chunk is None:
                notes.append(f"chunk_id inconnu « {src.chunk_id} » retiré")
        if chunk is not None and chunk.document_id != src.document_id:
            notes.append(f"document_id incohérent avec le chunk « {chunk.chunk_id} » (corrigé)")
        document_id = chunk.document_id if chunk is not None else src.document_id
        if document_id not in self.by_doc:
            return None, notes + [f"document_id inconnu « {document_id} » : source retirée"]

        candidates = [chunk] if chunk is not None else self.by_doc[document_id]
        page = src.page
        if page is not None:
            if not any(c.page == page for c in candidates):
                # Source sans pages (ex. fichier texte) : on retire la page inventée sans avertir.
                if any(c.page is not None for c in candidates):
                    notes.append(f"page {page} inconnue pour cette source (retirée)")
                page = None
        section = src.section
        if section is not None and not any(c.section == section for c in candidates):
            section = None
        quote = src.quote
        if quote:
            q = _norm(quote)
            if not q or not any(q in _norm(c.text) for c in candidates):
                notes.append("citation introuvable dans l'extrait (retirée)")
                quote = None
        cleaned = SourceRef(
            document_id=document_id,
            chunk_id=chunk.chunk_id if chunk is not None else None,
            page=page,
            section=section,
            quote=quote,
        )
        return cleaned, notes


def validate_result(
    result: GenerationResult,
    request: GenerationRequest,
    *,
    require_sources: bool = False,
    similarity_threshold: float = 0.88,
) -> GenerationResult:
    """Valide et nettoie `result` par rapport à `request`. Lève EngineError(invalid_output)."""
    warnings = list(result.warnings)

    # 1. Schéma : on revalide (protège contre model_construct / modifications après coup).
    try:
        items: list[Item] = _ITEMS_ADAPTER.validate_python([i.model_dump(mode="python") for i in result.items])
    except ValidationError:
        raise EngineError("Le résultat du moteur ne respecte pas le contrat de génération.", code="invalid_output") from None

    index = _SourceIndex(request)
    kept: list[Item] = []
    seen_keys: list[str] = []
    no_source = 0

    for pos, item in enumerate(items, start=1):
        label = f"Élément {pos}"

        # 2. Type attendu
        if item.type != request.item_type.value:
            warnings.append(f"{label} retiré : type « {item.type} » au lieu de « {request.item_type.value} ».")
            continue

        # 3. Contenu : champs non vides après nettoyage
        if not key_text(item).strip() or not item.explanation.strip():
            warnings.append(f"{label} retiré : texte vide.")
            continue

        # 4. Cohérence réponse / explication
        problem = _check_consistency(item)
        if problem:
            warnings.append(f"{label} retiré : {problem}.")
            continue

        # 5. Sources réelles
        if item.source is None:
            no_source += 1
            if require_sources:
                warnings.append(f"{label} retiré : aucune source.")
                continue
        else:
            cleaned, notes = index.check(item.source)
            for n in notes:
                warnings.append(f"{label} : {n}.")
            if cleaned is None and require_sources:
                warnings.append(f"{label} retiré : source invalide.")
                continue
            if cleaned is None:
                no_source += 1
            item = item.model_copy(update={"source": cleaned})

        # 6. Doublons
        key = _norm(key_text(item))
        if any(_similar(key, k, similarity_threshold) for k in seen_keys):
            warnings.append(f"{label} retiré : doublon d'un élément précédent.")
            continue
        seen_keys.append(key)
        kept.append(item)

    if no_source:
        warnings.append(f"{no_source} élément(s) sans source vérifiable.")

    if not kept:
        raise EngineError("Aucun élément valide après validation (sortie du moteur inexploitable).", code="invalid_output")

    # 7. Nombre d'items
    if len(kept) > request.count:
        warnings.append(f"{len(kept) - request.count} élément(s) en trop retiré(s) (demandé : {request.count}).")
        kept = kept[: request.count]
    elif len(kept) < request.count:
        warnings.append(f"Seulement {len(kept)} élément(s) valide(s) sur {request.count} demandé(s).")

    return result.model_copy(update={"items": kept, "warnings": warnings})
