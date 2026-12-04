"""Génération de texte et décodage structuré vers le format des items.

- `filter_logits` : température, top-k, top-p (noyau) appliqués aux logits du dernier jeton.
- `generate_free` : génération libre jusqu'à <eos> (comme generate_text_simple du lab 3,
  mais avec échantillonnage) ; le format n'est PAS garanti -> on mesure le taux de validité.
- `generate_constrained` : décodage guidé par la grammaire du type d'item (formats.GRAMMAR) :
  à chaque pas, les jetons interdits par la grammaire sont masqués (logit = -inf).
  Le TEXTE de chaque champ est entièrement choisi par le modèle ; seul l'ordre des
  marqueurs est imposé. Pour la réponse d'un QCM / vrai-faux, le modèle choisit parmi
  ses propres options celle qu'il juge la plus probable (log-vraisemblance moyenne).

Aucun contenu n'est écrit en dur : sans modèle entraîné, rien n'est produit.
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, field

import torch

from .formats import GRAMMAR, FormatError, parse_fields, prompt_ids, split_fields


@dataclass
class GenConfig:
    temperature: float = 0.6
    top_k: int | None = 20
    top_p: float | None = 0.9
    max_new_tokens: int = 160
    max_field_tokens: int = 48  # longueur max d'un champ en mode contraint
    greedy: bool = False


@dataclass
class GenOutput:
    task: str
    mode: str
    fields: list[tuple[str, str]] = field(default_factory=list)
    item: dict | None = None  # dictionnaire au format du contrat si le parsing réussit
    error: str | None = None
    raw_text: str = ""
    new_tokens: int = 0
    seconds: float = 0.0


def filter_logits(logits: torch.Tensor, temperature: float = 1.0, top_k: int | None = None,
                  top_p: float | None = None) -> torch.Tensor:
    """logits (vocab,) -> logits filtrés (les jetons exclus valent -inf)."""
    logits = logits / max(temperature, 1e-5)
    if top_k is not None and 0 < top_k < logits.size(-1):
        kth = torch.topk(logits, top_k).values[-1]
        logits = logits.masked_fill(logits < kth, float("-inf"))
    if top_p is not None and 0 < top_p < 1:
        sorted_logits, idx = torch.sort(logits, descending=True)
        probs = torch.softmax(sorted_logits, dim=-1)
        cum = torch.cumsum(probs, dim=-1)
        remove = cum - probs > top_p  # garde le plus petit ensemble dont la masse dépasse top_p
        sorted_logits = sorted_logits.masked_fill(remove, float("-inf"))
        logits = torch.full_like(logits, float("-inf")).scatter(0, idx, sorted_logits)
    return logits


def _pick(logits: torch.Tensor, cfg: GenConfig, gen: torch.Generator | None) -> int:
    if cfg.greedy:
        return int(torch.argmax(logits))
    filtered = filter_logits(logits, cfg.temperature, cfg.top_k, cfg.top_p)
    probs = torch.softmax(filtered, dim=-1)
    return int(torch.multinomial(probs, 1, generator=gen))


@torch.no_grad()
def _next_logits(model, ids: list[int]) -> torch.Tensor:
    ctx = model.cfg.context_length
    x = torch.tensor([ids[-ctx:]], dtype=torch.long)
    return model(x)[0, -1].float()


@torch.no_grad()
def _mean_logprob(model, prefix: list[int], continuation: list[int]) -> float:
    ids = (prefix + continuation)[-model.cfg.context_length:]
    n = len(continuation)
    logp = torch.log_softmax(model(torch.tensor([ids]))[0].float(), dim=-1)
    start = len(ids) - n
    tot = sum(float(logp[start - 1 + j, continuation[j]]) for j in range(n))
    return tot / max(1, n)


def _prompt(model, tok, task: str, context: str, cfg: GenConfig) -> list[int]:
    budget = model.cfg.context_length - cfg.max_new_tokens - 3
    return prompt_ids(tok, task, context, max_context_tokens=max(16, budget))


def _finish(out: GenOutput, tok, task: str, gen_ids: list[int], t0: float) -> GenOutput:
    out.new_tokens = len(gen_ids)
    out.raw_text = tok.decode(gen_ids)
    try:
        out.fields = split_fields(tok, gen_ids)
        out.item = parse_fields(task, out.fields)
    except FormatError as e:
        out.error = str(e)
    out.seconds = time.perf_counter() - t0
    return out


@torch.no_grad()
def generate_free(model, tok, task: str, context: str, cfg: GenConfig | None = None,
                  gen: torch.Generator | None = None) -> GenOutput:
    cfg = cfg or GenConfig()
    model.eval()
    t0 = time.perf_counter()
    ids = _prompt(model, tok, task, context, cfg)
    gen_ids: list[int] = []
    for _ in range(cfg.max_new_tokens):
        nxt = _pick(_next_logits(model, ids + gen_ids), cfg, gen)
        gen_ids.append(nxt)
        if nxt == tok.eos_id:
            break
    return _finish(GenOutput(task, "free"), tok, task, gen_ids, t0)


@torch.no_grad()
def generate_constrained(model, tok, task: str, context: str, cfg: GenConfig | None = None,
                         gen: torch.Generator | None = None) -> GenOutput:
    cfg = cfg or GenConfig()
    model.eval()
    t0 = time.perf_counter()
    grammar = GRAMMAR[task]
    marker_ids = [tok.special_id(m) for m, _, _ in grammar]
    vocab = model.cfg.vocab_size
    special_mask = torch.zeros(vocab, dtype=torch.bool)
    special_mask[:tok.n_special] = True

    ids = _prompt(model, tok, task, context, cfg)
    gen_ids: list[int] = [marker_ids[0]]
    counts = [0] * len(grammar)
    counts[0] = 1
    pos, field_len = 0, 0  # position dans la grammaire, longueur du champ courant
    options: list[list[int]] = []  # QCM : jetons de chaque option
    cur_field: list[int] = []

    def allowed_markers() -> list[int]:
        """Marqueurs autorisés après le champ courant (selon min/max de la grammaire)."""
        out = []
        if counts[pos] < grammar[pos][2]:
            out.append(pos)
        if counts[pos] >= grammar[pos][1]:
            j = pos + 1
            while j < len(grammar):
                out.append(j)
                if grammar[j][1] > 0:
                    break
                j += 1
        return out

    while len(gen_ids) < cfg.max_new_tokens:
        marker = grammar[pos][0]
        # Réponse QCM / vrai-faux : choix par vraisemblance parmi les candidats.
        if marker == "<ans>" and task in ("mcq", "true_false") and field_len == 0:
            if task == "mcq":
                cands = [o for o in options if o]
            else:
                cands = [tok.encode(" vrai"), tok.encode(" faux")]
            if not cands:
                break
            nxt_marker = [tok.special_id("<exp>")]
            scores = [_mean_logprob(model, ids + gen_ids, c + nxt_marker) for c in cands]
            best = cands[max(range(len(cands)), key=lambda i: scores[i])]
            gen_ids.extend(best)
            # la réponse choisie est figée : on passe directement à l'explication
            pos += 1
            counts[pos] += 1
            gen_ids.append(marker_ids[pos])
            field_len, cur_field = 0, []
            continue

        logits = _next_logits(model, ids + gen_ids)
        allowed = torch.zeros(vocab, dtype=torch.bool)
        if field_len == 0:
            allowed |= ~special_mask  # un champ contient au moins un jeton de texte
        else:
            if field_len < cfg.max_field_tokens:
                allowed |= ~special_mask
            nexts = allowed_markers()
            for j in nexts:
                allowed[marker_ids[j]] = True
            if pos == len(grammar) - 1 or (not nexts):
                allowed[tok.eos_id] = True
        logits = logits.masked_fill(~allowed, float("-inf"))
        nxt = _pick(logits, cfg, gen)
        gen_ids.append(nxt)
        if nxt == tok.eos_id:
            break
        if nxt in marker_ids and field_len > 0:
            if marker == "<opt>":
                options.append(cur_field)
            j = marker_ids.index(nxt) if marker_ids.count(nxt) == 1 else pos
            pos = j
            counts[pos] += 1
            field_len, cur_field = 0, []
        else:
            field_len += 1
            cur_field.append(nxt)
    if gen_ids[-1] != tok.eos_id:
        gen_ids.append(tok.eos_id)  # longueur max atteinte : on ferme (le parsing tranchera)
    return _finish(GenOutput(task, "constrained"), tok, task, gen_ids, t0)


def main() -> None:
    from .checkpoint import load_checkpoint, model_from_checkpoint

    ap = argparse.ArgumentParser(description="Génère un item à partir d'un contexte.")
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--task", default="mcq", choices=list(GRAMMAR))
    ap.add_argument("--context", required=True)
    ap.add_argument("--mode", default="constrained", choices=["constrained", "free"])
    ap.add_argument("--temperature", type=float, default=0.6)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--top-p", type=float, default=0.9)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    model, tok = model_from_checkpoint(load_checkpoint(args.checkpoint))
    cfg = GenConfig(temperature=args.temperature, top_k=args.top_k, top_p=args.top_p)
    gen = torch.Generator().manual_seed(args.seed)
    fn = generate_constrained if args.mode == "constrained" else generate_free
    out = fn(model, tok, args.task, args.context, cfg, gen)
    print("Texte brut :", out.raw_text)
    print("Item :", out.item if out.item else f"INVALIDE ({out.error})")
    print(f"{out.new_tokens} jetons en {out.seconds:.2f} s")


if __name__ == "__main__":
    main()
