"""Évaluation d'un checkpoint : perplexité, taux de sorties valides, exemples, temps, taille.

Usage (depuis la racine du dépôt) :
  set PYTHONPATH=ml
  .venv-ml\\Scripts\\python -m qrya_gpt.evaluate --checkpoint ml/checkpoints/qrya-gpt-instruct/ckpt_best.pt --per-task 20

Écrit ml/reports/eval_<run>.json et ml/reports/eval_<run>.md.
La validité d'un item est jugée avec le VRAI contrat du backend (app.contracts.generation).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import torch

from .checkpoint import load_checkpoint, model_from_checkpoint, write_json
from .dataset import InstructData, PretrainData
from .formats import TASKS, parse_fields
from .generate import GenConfig, generate_constrained, generate_free
from .train import evaluate_loss, load_examples

ML_DIR = Path(__file__).resolve().parents[1]
REPO = ML_DIR.parent


def contract_validator():
    """Renvoie une fonction item_dict -> (ok, erreur) basée sur le contrat pydantic du backend."""
    sys.path.insert(0, str(REPO / "backend"))
    from pydantic import TypeAdapter, ValidationError

    from app.contracts.generation import Item  # type: ignore

    adapter = TypeAdapter(Item)

    def check(item: dict) -> tuple[bool, str | None]:
        try:
            adapter.validate_python(item)
            return True, None
        except ValidationError as e:
            return False, e.errors()[0].get("msg", "invalide")

    return check


_WORD = re.compile(r"\w+", re.UNICODE)


def _words(s: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(s)]


def token_f1(pred: str, ref: str) -> float:
    p, r = _words(pred), _words(ref)
    if not p or not r:
        return 0.0
    common = 0
    rc = defaultdict(int)
    for w in r:
        rc[w] += 1
    for w in p:
        if rc[w] > 0:
            common += 1
            rc[w] -= 1
    if common == 0:
        return 0.0
    prec, rec = common / len(p), common / len(r)
    return 2 * prec * rec / (prec + rec)


PRIMARY = {"mcq": "question", "true_false": "statement", "open": "question", "flashcard": "back", "summary": "content"}


def copy_rate(item: dict, context: str) -> float:
    """Part des mots générés (champs principaux) présents dans le contexte : proxy de fidélité."""
    ctx = set(_words(context))
    texts = []
    for k, v in item.items():
        if k in ("type", "explanation", "correct_answer"):
            continue
        texts.extend(v if isinstance(v, list) else [v] if isinstance(v, str) else [])
    ws = [w for t in texts for w in _words(t)]
    return sum(w in ctx for w in ws) / len(ws) if ws else 0.0


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description="Évalue un checkpoint QRYA-GPT.")
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--data-dir", default=str(ML_DIR / "data" / "processed"))
    ap.add_argument("--out-dir", default=str(ML_DIR / "reports"))
    ap.add_argument("--per-task", type=int, default=20, help="exemples de validation générés par type")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    ckpt_path = Path(args.checkpoint)
    payload = load_checkpoint(ckpt_path)
    model, tok = model_from_checkpoint(payload)
    data_dir = Path(args.data_dir)
    check = contract_validator()
    report: dict = {
        "checkpoint": str(ckpt_path.relative_to(REPO) if ckpt_path.is_absolute() and REPO in ckpt_path.parents else ckpt_path),
        "run_name": payload["run_name"], "stage": payload["stage"], "step": payload["step"],
        "checkpoint_created_at": payload["created_at"], "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model_config": payload["model_config"], "threads": torch.get_num_threads(),
    }

    # ---- taille
    n_params = model.num_parameters()
    report["size"] = {
        "num_parameters": n_params,
        "param_memory_mb_fp32": round(n_params * 4 / 2**20, 2),
        "checkpoint_file_mb": round(ckpt_path.stat().st_size / 2**20, 2),
    }

    # ---- perplexités (validation = sections jamais vues à l'entraînement)
    t = time.perf_counter()
    corpus_val = PretrainData(tok, [(data_dir / "corpus_val.txt").read_text(encoding="utf-8")], 128)
    lm_loss_val = evaluate_loss(model, corpus_val, 16)
    val_ex = load_examples(data_dir / "instruct_val.jsonl")
    inst_val = InstructData(tok, val_ex, model.cfg.context_length)
    inst_loss_val = evaluate_loss(model, inst_val, 16)
    report["perplexity"] = {
        "corpus_val_loss": round(lm_loss_val, 4), "corpus_val_ppl": round(math.exp(lm_loss_val), 2),
        "corpus_val_tokens": len(corpus_val),
        "instruct_val_target_loss": round(inst_loss_val, 4), "instruct_val_target_ppl": round(math.exp(inst_loss_val), 2),
        "instruct_val_examples": len(inst_val), "seconds": round(time.perf_counter() - t, 1),
    }
    print("Perplexités :", report["perplexity"], flush=True)

    # ---- génération sur la validation : validité du format, fidélité, temps
    gen = torch.Generator().manual_seed(args.seed)
    cfg = GenConfig()
    by_task: dict[str, list] = defaultdict(list)
    for ex in val_ex:
        if len(by_task[ex.task]) < args.per_task:
            by_task[ex.task].append(ex)
    results: dict = {}
    examples_md: list[dict] = []
    total_tokens, total_seconds = 0, 0.0
    for mode, fn in (("free", generate_free), ("constrained", generate_constrained)):
        res_mode = {}
        for task in TASKS:
            stats = {"n": 0, "parsed": 0, "contract_valid": 0, "f1_primary": [], "copy_rate": [],
                     "mcq_answer_match": [], "errors": defaultdict(int), "seconds": []}
            for i, ex in enumerate(by_task.get(task, [])):
                out = fn(model, tok, task, ex.context, cfg, gen)
                stats["n"] += 1
                stats["seconds"].append(out.seconds)
                total_tokens += out.new_tokens
                total_seconds += out.seconds
                ok = False
                if out.item is not None:
                    stats["parsed"] += 1
                    ok, err = check(out.item)
                    if ok:
                        stats["contract_valid"] += 1
                        ref = parse_fields(task, ex.fields)
                        stats["f1_primary"].append(token_f1(out.item[PRIMARY[task]], ref[PRIMARY[task]]))
                        stats["copy_rate"].append(copy_rate(out.item, ex.context))
                        if task in ("mcq", "true_false"):
                            stats["mcq_answer_match"].append(float(out.item["correct_answer"] == ref["correct_answer"]))
                    else:
                        stats["errors"][f"contrat: {err}"] += 1
                else:
                    err = re.sub(r"trouvé \d+", "trouvé n", out.error or "?")[:60]
                    stats["errors"][f"format: {err}"] += 1
                if i < 2 and mode == "constrained" or (i < 1 and mode == "free"):
                    examples_md.append({"mode": mode, "task": task, "context": ex.context,
                                        "reference": parse_fields(task, ex.fields),
                                        "generated_raw": out.raw_text, "valid": ok, "error": out.error})
            n = max(1, stats["n"])
            avg = lambda xs: round(sum(xs) / len(xs), 3) if xs else None  # noqa: E731
            res_mode[task] = {
                "n": stats["n"], "parse_rate": round(stats["parsed"] / n, 3),
                "valid_rate": round(stats["contract_valid"] / n, 3),
                "f1_primary_vs_reference": avg(stats["f1_primary"]),
                "copy_rate_from_context": avg(stats["copy_rate"]),
                "answer_matches_reference": avg(stats["mcq_answer_match"]),
                "mean_seconds_per_item": avg(stats["seconds"]),
                "top_errors": dict(sorted(stats["errors"].items(), key=lambda kv: -kv[1])[:4]),
            }
            print(mode, task, res_mode[task], flush=True)
        tot_n = sum(v["n"] for v in res_mode.values())
        res_mode["overall_valid_rate"] = round(sum(v["valid_rate"] * v["n"] for v in res_mode.values()) / max(1, tot_n), 3)
        results[mode] = res_mode
    report["generation"] = results
    report["generation_config"] = vars(cfg)
    report["speed"] = {"tokens_generated": total_tokens, "seconds": round(total_seconds, 1),
                       "tokens_per_second": round(total_tokens / max(1e-9, total_seconds), 1)}
    try:
        import psutil

        report["size"]["process_rss_mb"] = round(psutil.Process(os.getpid()).memory_info().rss / 2**20, 1)
    except ImportError:
        report["size"]["process_rss_mb"] = None
    report["examples"] = examples_md

    out_dir = Path(args.out_dir)
    name = f"eval_{payload['run_name']}"
    write_json(out_dir / f"{name}.json", report)
    (out_dir / f"{name}.md").write_text(to_markdown(report), encoding="utf-8")
    print(f"Rapport écrit : {out_dir / name}.json / .md")
    return report


def to_markdown(r: dict) -> str:
    p, s = r["perplexity"], r["size"]
    lines = [
        f"# Évaluation QRYA-GPT — {r['run_name']}",
        "",
        f"- Checkpoint : `{r['checkpoint']}` (étape `{r['stage']}`, pas {r['step']}, créé {r['checkpoint_created_at']})",
        f"- Évalué le {r['evaluated_at']} sur CPU ({r['threads']} threads)",
        f"- Paramètres : {s['num_parameters']:,} | mémoire des poids (fp32) : {s['param_memory_mb_fp32']} Mo | "
        f"fichier : {s['checkpoint_file_mb']} Mo | RSS du processus : {s.get('process_rss_mb')} Mo",
        "",
        "## Perplexité (validation = sections jamais vues)",
        "",
        f"- Corpus (modèle de langage) : perte {p['corpus_val_loss']} → perplexité **{p['corpus_val_ppl']}** "
        f"({p['corpus_val_tokens']} jetons)",
        f"- Cibles instruction (partie à prédire) : perte {p['instruct_val_target_loss']} → perplexité "
        f"**{p['instruct_val_target_ppl']}** ({p['instruct_val_examples']} exemples)",
        "",
        "## Sorties au format valide (contrat backend)",
        "",
        "| Mode | Type | n | parsées | valides | F1 champ principal | taux de copie du contexte | réponse = référence | s/item |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for mode, res in r["generation"].items():
        for task in TASKS:
            v = res.get(task)
            if not v:
                continue
            lines.append(f"| {mode} | {task} | {v['n']} | {v['parse_rate']:.0%} | {v['valid_rate']:.0%} | "
                         f"{v['f1_primary_vs_reference']} | {v['copy_rate_from_context']} | "
                         f"{v['answer_matches_reference']} | {v['mean_seconds_per_item']} |")
        lines.append(f"| {mode} | **global** | | | **{res['overall_valid_rate']:.0%}** | | | | |")
    lines += [
        "",
        f"Vitesse : {r['speed']['tokens_per_second']} jetons/s ({r['speed']['tokens_generated']} jetons en "
        f"{r['speed']['seconds']} s). Paramètres de génération : {r['generation_config']}.",
        "",
        "Lecture : *free* = génération libre (le format dépend uniquement du modèle) ; *constrained* = "
        "décodage guidé par la grammaire (l'ordre des balises est imposé, le texte vient du modèle). "
        "« F1 » compare au texte de référence produit par les gabarits ; « taux de copie » = part des mots "
        "générés présents dans le contexte.",
        "",
        "## Exemples qualitatifs (validation)",
        "",
    ]
    for e in r["examples"]:
        lines += [f"### {e['task']} — {e['mode']} — {'valide' if e['valid'] else 'invalide'}",
                  "", f"**Contexte** : {e['context']}", "", "**Sortie brute** :", "", "```",
                  e["generated_raw"], "```", ""]
        if e["error"]:
            lines += [f"Erreur : {e['error']}", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
