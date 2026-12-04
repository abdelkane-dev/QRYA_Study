"""Format balisé des items pédagogiques (entrée/sortie du modèle).

Prompt  : <bos> <task:TYPE> <ctx> texte_du_contexte
Cible   : champs balisés puis <eos>, par exemple pour un QCM :
          <q> question <opt> A <opt> B <opt> C <ans> B <exp> explication <eos>

Le modèle apprend à produire la cible ; `parse_fields` reconstruit un dictionnaire
compatible avec le contrat `backend/app/contracts/generation.py` (sans source ni difficulté,
ajoutées par l'adaptateur à partir de la requête).
"""
from __future__ import annotations

from dataclasses import dataclass

TASKS = ("mcq", "true_false", "open", "flashcard", "summary")

# Grammaire de chaque type : (marqueur, min, max) dans l'ordre.
GRAMMAR: dict[str, list[tuple[str, int, int]]] = {
    "mcq": [("<q>", 1, 1), ("<opt>", 3, 6), ("<ans>", 1, 1), ("<exp>", 1, 1)],
    "true_false": [("<stmt>", 1, 1), ("<ans>", 1, 1), ("<exp>", 1, 1)],
    "open": [("<q>", 1, 1), ("<ans>", 1, 1), ("<kp>", 0, 5), ("<exp>", 1, 1)],
    "flashcard": [("<front>", 1, 1), ("<back>", 1, 1), ("<exp>", 1, 1)],
    "summary": [("<head>", 1, 1), ("<content>", 1, 1), ("<bp>", 0, 6), ("<exp>", 1, 1)],
}

TRUE_WORDS = {"vrai", "true", "oui"}
FALSE_WORDS = {"faux", "false", "non"}


class FormatError(ValueError):
    """La sortie du modèle ne respecte pas la grammaire attendue."""


@dataclass
class Example:
    task: str
    context: str
    fields: list[tuple[str, str]]  # [(marqueur, texte), ...]
    section: str = ""


def task_token(task: str) -> str:
    if task not in TASKS:
        raise ValueError(f"tâche inconnue : {task}")
    return f"<task:{task}>"


def check_fields(task: str, fields: list[tuple[str, str]]) -> None:
    """Vérifie l'ordre et le nombre de chaque marqueur, et qu'aucun champ n'est vide."""
    grammar = GRAMMAR[task]
    i = 0
    for marker, lo, hi in grammar:
        n = 0
        while i < len(fields) and fields[i][0] == marker:
            if not fields[i][1].strip():
                raise FormatError(f"champ vide après {marker}")
            n += 1
            i += 1
        if n < lo or n > hi:
            raise FormatError(f"{marker} attendu entre {lo} et {hi} fois, trouvé {n}")
    if i != len(fields):
        raise FormatError(f"marqueur inattendu : {fields[i][0]}")


def parse_fields(task: str, fields: list[tuple[str, str]]) -> dict:
    """Champs balisés -> dictionnaire au format du contrat (type, question, options...)."""
    fields = [(m, " ".join(t.split())) for m, t in fields]
    check_fields(task, fields)
    get = lambda m: [t for mm, t in fields if mm == m]  # noqa: E731
    exp = get("<exp>")[0]
    if task == "mcq":
        opts = get("<opt>")
        ans = get("<ans>")[0]
        if len({o.lower() for o in opts}) != len(opts):
            raise FormatError("options en double")
        if ans not in opts:
            raise FormatError("la réponse n'est pas une des options")
        return {"type": "mcq", "question": get("<q>")[0], "options": opts, "correct_answer": ans, "explanation": exp}
    if task == "true_false":
        a = get("<ans>")[0].lower().strip(" .")
        if a in TRUE_WORDS:
            val = True
        elif a in FALSE_WORDS:
            val = False
        else:
            raise FormatError(f"réponse vrai/faux illisible : {a!r}")
        return {"type": "true_false", "statement": get("<stmt>")[0], "correct_answer": val, "explanation": exp}
    if task == "open":
        return {"type": "open", "question": get("<q>")[0], "expected_answer": get("<ans>")[0],
                "key_points": get("<kp>"), "explanation": exp}
    if task == "flashcard":
        return {"type": "flashcard", "front": get("<front>")[0], "back": get("<back>")[0], "explanation": exp}
    if task == "summary":
        return {"type": "summary", "heading": get("<head>")[0], "content": get("<content>")[0],
                "bullet_points": get("<bp>"), "explanation": exp}
    raise ValueError(task)


def split_fields(tokenizer, ids: list[int]) -> list[tuple[str, str]]:
    """Découpe une suite d'identifiants générés en champs [(marqueur, texte)].
    S'arrête à <eos>. Lève FormatError si du texte précède le premier marqueur."""
    markers = {tokenizer.special_id(m) for g in GRAMMAR.values() for m, _, _ in g}
    fields: list[tuple[str, list[int]]] = []
    for i in ids:
        if i == tokenizer.eos_id:
            break
        if i in markers:
            fields.append((tokenizer.special_tokens[i], []))
        elif i < tokenizer.n_special:
            raise FormatError(f"jeton spécial inattendu : {tokenizer.special_tokens[i]}")
        else:
            if not fields:
                raise FormatError("texte avant le premier marqueur")
            fields[-1][1].append(i)
    return [(m, tokenizer.decode(t).strip()) for m, t in fields]


def prompt_ids(tokenizer, task: str, context: str, max_context_tokens: int | None = None) -> list[int]:
    """<bos> <task:X> <ctx> contexte. Le contexte (non fiable) est encodé sans jetons spéciaux."""
    ctx = tokenizer.encode(context, allow_special=False)
    if max_context_tokens is not None:
        ctx = ctx[:max_context_tokens]
    return [tokenizer.bos_id, tokenizer.special_id(task_token(task)), tokenizer.special_id("<ctx>")] + ctx


def target_ids(tokenizer, fields: list[tuple[str, str]]) -> list[int]:
    out: list[int] = []
    for marker, text in fields:
        out.append(tokenizer.special_id(marker))
        out.extend(tokenizer.encode(" " + text.strip(), allow_special=False))
    out.append(tokenizer.eos_id)
    return out
