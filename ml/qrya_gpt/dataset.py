"""Préparation des données.

1. Corpus de base : textes français rédigés localement pour ce projet (ml/data/corpus/*.txt,
   provenance détaillée dans ml/README.md). Chaque fichier contient des sections
   « # Titre » suivies d'un paragraphe.
2. Jeu « instruction » SYNTHÉTIQUE, produit par RÈGLES (gabarits) à partir des phrases
   du corpus : on repère les phrases définitoires (« X est Y », « X mesure Y »...) et on
   fabrique contexte -> QCM / vrai-faux / question ouverte / flashcard / résumé.
   Aucune de ces paires n'est écrite par un humain ni « réelle » : ce sont des gabarits.
3. Tenseurs PyTorch : fenêtres aléatoires (pré-entraînement) et paires prompt/cible avec
   masque de perte (seule la cible compte dans la perte).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from .formats import Example, prompt_ids, target_ids

# ---------------------------------------------------------------------------- corpus

@dataclass
class Section:
    title: str
    text: str
    source_file: str
    sentences: list[str] = field(default_factory=list)


_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀÂÉÈÊÎÔÛÇ])")


def split_sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    return [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]


def load_corpus(corpus_dir: str | Path) -> list[Section]:
    sections: list[Section] = []
    for path in sorted(Path(corpus_dir).glob("*.txt")):
        title, lines = None, []
        for line in path.read_text(encoding="utf-8").splitlines() + ["# "]:
            if line.startswith("# "):
                if title is not None and lines:
                    text = " ".join(lines)
                    sections.append(Section(title, text, path.name, split_sentences(text)))
                title, lines = line[2:].strip(), []
            elif line.strip():
                lines.append(line.strip())
    return sections


def split_sections(sections: list[Section], val_fraction: float, seed: int) -> tuple[list[Section], list[Section]]:
    """Découpage par SECTION (et non par phrase) : la validation porte sur des textes jamais vus."""
    idx = list(range(len(sections)))
    random.Random(seed).shuffle(idx)
    n_val = max(1, round(len(sections) * val_fraction))
    val_idx = set(idx[:n_val])
    train = [s for i, s in enumerate(sections) if i not in val_idx]
    val = [s for i, s in enumerate(sections) if i in val_idx]
    return train, val


# ---------------------------------------------------------------- phrases définitoires

_DET = r"(?:(?:Le|La|Les|Un|Une|Des)\s+|L['’])"
_VERBS = (
    "est|sont|désigne|désignent|permet|permettent|sert à|servent à|mesure|mesurent|signifie|"
    "représente|représentent|contient|contiennent|produit|décrit|repose sur|consiste|"
    "transforme|empêche|indique|compte|évalue|organise|traduit|utilise|fusionne|calcule|"
    "découpe|combine|regroupe|protège|relie|ajoute|ramène|associe|achemine|décide|détermine|"
    "fournit|favorise|pousse|aide|copie|libère|concentre|décompose|sépare"
)
_DEF_RE = re.compile(
    rf"^(?P<subj>{_DET}[^,;:]{{2,70}}?|[A-Z][\wéèê-]+)\s+(?P<verb>{_VERBS})\s+(?P<pred>.{{6,160}}?)\.?$"
)
_PRED_DET = re.compile(r"^(?:un|une|le|la|les|l['’]|des|du|de|d['’]|ce|cette|ces)\b", re.IGNORECASE)
_BAD_SUBJ_END = {"se", "ne", "qui", "que", "s", "n"}


@dataclass(frozen=True)
class Definition:
    sentence: str
    subj: str
    verb: str
    pred: str
    section: str
    index: int  # position de la phrase dans la section


def extract_definition(sentence: str, section: str = "", index: int = 0) -> Definition | None:
    m = _DEF_RE.match(sentence.strip())
    if not m:
        return None
    subj, verb, pred = m.group("subj").strip(), m.group("verb"), m.group("pred").strip()
    if subj.split()[-1].lower().strip("'’") in _BAD_SUBJ_END:
        return None
    if verb in ("est", "sont") and not _PRED_DET.match(pred):
        return None  # évite les formes passives (« est entraîné »)
    return Definition(sentence.strip(), subj, verb, pred, section, index)


def _lower_subj(subj: str) -> str:
    first = subj.split()[0] if " " in subj else subj
    if re.match(r"^(Le|La|Les|Un|Une|Des)$", first) or subj.startswith(("L'", "L’")):
        return subj[0].lower() + subj[1:]
    return subj  # nom propre (Python, Internet...)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def make_question(d: Definition) -> str:
    s = _lower_subj(d.subj)
    if d.verb == "est":
        que = "Qu'est-ce qu'" if re.match(r"^[aeiouhéèêàâîôûAEIOUHÉ]", s) else "Qu'est-ce que "
        return f"{que}{s} ?"
    if d.verb == "sont":
        return f"Que sont {s} ?"
    if d.verb in ("sert à", "servent à"):
        return f"À quoi {d.verb.split()[0]} {s} ?"
    if d.verb == "consiste":
        return f"En quoi consiste {s} ?"
    if d.verb == "repose sur":
        return f"Sur quoi repose {s} ?"
    que = "Qu'" if re.match(r"^[aeiouhéè]", d.verb) else "Que "
    return f"{que}{d.verb} {s} ?"


def answer_text(d: Definition) -> str:
    """Réponse courte attendue : le prédicat (avec le verbe s'il porte le sens)."""
    if d.verb in ("est", "sont", "sert à", "servent à", "consiste", "repose sur", "permet", "permettent"):
        return _cap(d.pred)
    return _cap(f"{d.verb} {d.pred}")


def key_points(pred: str) -> list[str]:
    parts = [p.strip(" ,.") for p in re.split(r",\s+| et ", pred) if p.strip(" ,.")]
    parts = [p for p in parts if len(p.split()) >= 2]
    return [_cap(p) for p in parts] if len(parts) >= 2 else [_cap(pred)]


# --------------------------------------------------------------- gabarits d'exemples

def _windows(n_sent: int, i: int, size: int, rng: random.Random, n: int) -> list[tuple[int, int]]:
    """Fenêtres [a, b) de `size` phrases contenant la phrase i (positions variées)."""
    starts = sorted({min(max(0, i - k), max(0, n_sent - size)) for k in range(size)})
    rng.shuffle(starts)
    return [(a, min(n_sent, a + size)) for a in starts[:n]]


def _distractors(d: Definition, window_defs: list[Definition], pool: list[Definition],
                 rng: random.Random, k: int) -> list[str]:
    """Mauvaises réponses : d'abord les autres définitions du contexte, puis le reste du split."""
    correct = answer_text(d).lower()
    out: list[str] = []
    local = [w for w in window_defs if w is not d]
    rng.shuffle(local)
    others = [p for p in pool if p.section != d.section]
    rng.shuffle(others)
    same_verb = [p for p in others if p.verb == d.verb]
    for cand in local + same_verb + others:
        a = answer_text(cand)
        if a.lower() != correct and a.lower() not in {o.lower() for o in out}:
            out.append(a)
        if len(out) == k:
            break
    return out


def build_examples(sections: list[Section], seed: int = 0, windows_per_def: int = 3,
                   window_size: int = 3) -> list[Example]:
    rng = random.Random(seed)
    sec_defs: list[list[Definition]] = []
    for s in sections:
        defs = []
        for i, sent in enumerate(s.sentences):
            d = extract_definition(sent, s.title, i)
            if d:
                defs.append(d)
        sec_defs.append(defs)
    pool = [d for defs in sec_defs for d in defs]

    examples: list[Example] = []
    for s, defs in zip(sections, sec_defs):
        n = len(s.sentences)
        for d in defs:
            for wi, (a, b) in enumerate(_windows(n, d.index, window_size, rng, windows_per_def)):
                ctx = " ".join(s.sentences[a:b])
                wdefs = [x for x in defs if a <= x.index < b]
                exp = f"Le texte dit : {d.sentence}"
                # QCM
                dis = _distractors(d, wdefs, pool, rng, 3)
                if len(dis) >= 2:
                    opts = dis + [answer_text(d)]
                    rng.shuffle(opts)
                    examples.append(Example("mcq", ctx, [("<q>", make_question(d))]
                                            + [("<opt>", o) for o in opts]
                                            + [("<ans>", answer_text(d)), ("<exp>", exp)], s.title))
                # Vrai / faux (alterné vrai puis faux selon la fenêtre)
                same = [p for p in pool if p.verb == d.verb and p.pred != d.pred]
                if wi % 2 == 1 and same:
                    other = rng.choice(same)
                    stmt = f"{d.subj} {d.verb} {other.pred}."
                    examples.append(Example("true_false", ctx, [("<stmt>", stmt), ("<ans>", "faux"),
                                                                ("<exp>", "Faux. " + exp)], s.title))
                else:
                    examples.append(Example("true_false", ctx, [("<stmt>", d.sentence), ("<ans>", "vrai"),
                                                                ("<exp>", "Vrai. " + exp)], s.title))
                # Question ouverte
                examples.append(Example("open", ctx, [("<q>", make_question(d)), ("<ans>", d.sentence)]
                                        + [("<kp>", k) for k in key_points(d.pred)]
                                        + [("<exp>", exp)], s.title))
                # Flashcard
                examples.append(Example("flashcard", ctx, [("<front>", _cap(d.subj)), ("<back>", answer_text(d)),
                                                           ("<exp>", exp)], s.title))
        # Résumés extractifs : fenêtres de 4 phrases
        for a in range(0, max(1, n - 3), 1):
            b = min(n, a + 4)
            wdefs = [x for x in defs if a <= x.index < b]
            if not wdefs:
                continue
            heading = _cap(wdefs[0].subj)
            content = " ".join(s.sentences[a:min(b, a + 2)])
            bps = [f"{_cap(x.subj)} : {' '.join(x.pred.split()[:10])}" for x in wdefs[:4]]
            examples.append(Example("summary", " ".join(s.sentences[a:b]),
                                    [("<head>", heading), ("<content>", content)]
                                    + [("<bp>", bp) for bp in bps]
                                    + [("<exp>", "Résumé extractif des phrases principales du passage.")], s.title))
    rng.shuffle(examples)
    return examples


def pretrain_texts(sections: list[Section]) -> list[str]:
    return [f"{s.title}\n{s.text}" for s in sections]


# --------------------------------------------------------------------------- tenseurs

def encode_example(tokenizer, ex: Example, max_len: int) -> tuple[list[int], list[int]] | None:
    """Renvoie (entrée, cible) décalées d'un jeton ; cible = -100 sur le prompt.
    Le contexte est raccourci si la séquence dépasse max_len ; None si impossible."""
    tgt = target_ids(tokenizer, ex.fields)
    budget = max_len + 1 - len(tgt) - 3
    if budget < 16:
        return None
    p = prompt_ids(tokenizer, ex.task, ex.context, max_context_tokens=budget)
    seq = p + tgt
    x, y = seq[:-1], seq[1:]
    y = [-100] * (len(p) - 1) + y[len(p) - 1:]
    return x, y


class InstructData:
    """Paires prompt/cible pré-encodées, servies par lots avec remplissage (<pad>)."""

    def __init__(self, tokenizer, examples: list[Example], max_len: int) -> None:
        self.pad_id = tokenizer.pad_id
        self.items = []
        self.dropped = 0
        for ex in examples:
            enc = encode_example(tokenizer, ex, max_len)
            if enc is None:
                self.dropped += 1
            else:
                self.items.append(enc)

    def __len__(self) -> int:
        return len(self.items)

    def batch(self, indices: list[int]):
        import torch

        rows = [self.items[i] for i in indices]
        t = max(len(x) for x, _ in rows)
        xb = torch.full((len(rows), t), self.pad_id, dtype=torch.long)
        yb = torch.full((len(rows), t), -100, dtype=torch.long)
        for r, (x, y) in enumerate(rows):
            xb[r, :len(x)] = torch.tensor(x)
            yb[r, :len(y)] = torch.tensor(y)
        return xb, yb

    def num_target_tokens(self) -> int:
        return sum(sum(1 for v in y if v != -100) for _, y in self.items)


class PretrainData:
    """Flux continu de jetons ; on tire des fenêtres aléatoires (cible = entrée décalée)."""

    def __init__(self, tokenizer, texts: list[str], max_len: int) -> None:
        ids: list[int] = []
        for t in texts:
            ids += [tokenizer.bos_id] + tokenizer.encode(t) + [tokenizer.eos_id]
        import torch

        self.ids = ids
        self.data = torch.tensor(ids, dtype=torch.long)
        self.max_len = min(max_len, len(ids) - 2)

    def __len__(self) -> int:
        return len(self.ids)

    def batch_random(self, batch_size: int, gen):
        import torch

        data = self.data
        starts = torch.randint(0, len(self.ids) - self.max_len - 1, (batch_size,), generator=gen)
        xb = torch.stack([data[s:s + self.max_len] for s in starts])
        yb = torch.stack([data[s + 1:s + 1 + self.max_len] for s in starts])
        return xb, yb

    def sequential_batches(self, batch_size: int):
        """Fenêtres disjointes couvrant tout le flux (pour une perplexité déterministe)."""
        import torch

        data = self.data
        L = self.max_len
        starts = list(range(0, len(self.ids) - L - 1, L))
        for i in range(0, len(starts), batch_size):
            ss = starts[i:i + batch_size]
            yield (torch.stack([data[s:s + L] for s in ss]), torch.stack([data[s + 1:s + 1 + L] for s in ss]))
