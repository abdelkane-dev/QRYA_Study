"""Entraînement de QRYA-GPT sur CPU.

Deux étapes :
  1. pretrain : modèle de langage sur le corpus (prédire le jeton suivant, perte sur tout).
  2. instruct : adaptation pédagogique sur les paires contexte -> item ; la perte ne porte
     QUE sur la partie à prédire (la cible), le prompt est masqué (cible = -100).

Exemples (depuis la racine du dépôt) :
  .venv-ml\\Scripts\\python -m qrya_gpt.train --stage pretrain --preset tiny --max-steps 600 --run-name qrya-gpt-pretrain
  .venv-ml\\Scripts\\python -m qrya_gpt.train --stage instruct --init-from ml/checkpoints/qrya-gpt-pretrain/ckpt_best.pt \\
        --max-steps 3000 --run-name qrya-gpt-instruct
  (ajouter --resume pour reprendre un run interrompu depuis ckpt_last.pt)
(lancer avec PYTHONPATH=ml, ou depuis le dossier ml/)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import torch

from .checkpoint import load_checkpoint, model_from_checkpoint, save_checkpoint, write_json
from .config import get_config
from .dataset import InstructData, PretrainData
from .formats import Example
from .model import GPTModel, lm_loss
from .tokenizer import BPETokenizer

ML_DIR = Path(__file__).resolve().parents[1]


def lr_at(step: int, max_steps: int, warmup: int, lr: float, min_lr: float) -> float:
    """Warmup linéaire puis décroissance cosinus jusqu'à min_lr."""
    if step < warmup:
        return lr * (step + 1) / warmup
    progress = min(1.0, (step - warmup) / max(1, max_steps - warmup))
    return min_lr + 0.5 * (lr - min_lr) * (1.0 + math.cos(math.pi * progress))


def make_optimizer(model: GPTModel, lr: float, weight_decay: float) -> torch.optim.AdamW:
    decay, no_decay = [], []
    for p in model.parameters():
        (decay if p.dim() >= 2 else no_decay).append(p)  # pas de décroissance sur biais / LayerNorm
    return torch.optim.AdamW([{"params": decay, "weight_decay": weight_decay},
                              {"params": no_decay, "weight_decay": 0.0}], lr=lr, betas=(0.9, 0.95))


def load_examples(path: Path) -> list[Example]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            out.append(Example(d["task"], d["context"], [tuple(x) for x in d["fields"]], d.get("section", "")))
    return out


@torch.no_grad()
def evaluate_loss(model: GPTModel, data, batch_size: int) -> float:
    """Perte moyenne par jeton cible sur tout le jeu (déterministe)."""
    model.eval()
    total, n = 0.0, 0
    if isinstance(data, InstructData):
        batches = (data.batch(list(range(i, min(i + batch_size, len(data))))) for i in range(0, len(data), batch_size))
    else:
        batches = data.sequential_batches(batch_size)
    for xb, yb in batches:
        logits = model(xb)
        cnt = int((yb != -100).sum())
        total += float(lm_loss(logits, yb)) * cnt
        n += cnt
    model.train()
    return total / max(1, n)


def train_step(model: GPTModel, opt: torch.optim.Optimizer, xb: torch.Tensor, yb: torch.Tensor,
               grad_clip: float) -> tuple[float, float]:
    logits = model(xb)
    loss = lm_loss(logits, yb)
    opt.zero_grad(set_to_none=True)
    loss.backward()
    gnorm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip))
    opt.step()
    return float(loss.detach()), gnorm


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Entraîne QRYA-GPT (CPU).")
    ap.add_argument("--stage", choices=["pretrain", "instruct"], required=True)
    ap.add_argument("--data-dir", default=str(ML_DIR / "data" / "processed"))
    ap.add_argument("--out-dir", default=str(ML_DIR / "checkpoints"))
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--preset", default="tiny")
    ap.add_argument("--context-length", type=int, default=None)
    ap.add_argument("--dropout", type=float, default=None)
    ap.add_argument("--init-from", default=None, help="checkpoint de départ (poids seulement)")
    ap.add_argument("--resume", action="store_true", help="reprend ckpt_last.pt du run (poids + optimiseur + pas)")
    ap.add_argument("--max-steps", type=int, default=1000)
    ap.add_argument("--max-minutes", type=float, default=None, help="arrêt propre après ce temps")
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--block-size", type=int, default=128, help="longueur des fenêtres de pré-entraînement")
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--min-lr", type=float, default=1e-4)
    ap.add_argument("--warmup", type=int, default=100)
    ap.add_argument("--weight-decay", type=float, default=0.1)
    ap.add_argument("--grad-clip", type=float, default=1.0)
    ap.add_argument("--eval-every", type=int, default=100)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--threads", type=int, default=None)
    return ap.parse_args(argv)


def main(argv=None) -> dict:
    args = parse_args(argv)
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    if args.threads:
        torch.set_num_threads(args.threads)
    run_name = args.run_name or f"qrya-gpt-{args.stage}"
    run_dir = Path(args.out_dir) / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    data_dir = Path(args.data_dir)

    # ---------------------------------------------------------- modèle et tokenizer
    start_step, best_val, opt_state = 0, float("inf"), None
    if args.resume and (run_dir / "ckpt_last.pt").exists():
        payload = load_checkpoint(run_dir / "ckpt_last.pt")
        model, tok = model_from_checkpoint(payload)
        start_step = payload["step"]
        best_val = payload["metrics"].get("best_val_loss", float("inf"))
        opt_state = payload["optimizer"]
        print(f"Reprise de {run_dir / 'ckpt_last.pt'} au pas {start_step}")
    elif args.init_from:
        model, tok = model_from_checkpoint(load_checkpoint(args.init_from))
        print(f"Initialisation depuis {args.init_from}")
    else:
        tok = BPETokenizer.load(data_dir / "tokenizer.json")
        overrides = {"vocab_size": tok.vocab_size}
        if args.context_length:
            overrides["context_length"] = args.context_length
        if args.dropout is not None:
            overrides["drop_rate"] = args.dropout
        model = GPTModel(get_config(args.preset, **overrides))
    model.train()
    ctx_len = model.cfg.context_length
    print(f"Paramètres : {model.num_parameters():,} | config : {model.cfg.to_dict()}")

    # ---------------------------------------------------------------------- données
    gen = torch.Generator().manual_seed(args.seed)
    if args.stage == "pretrain":
        block = min(args.block_size, ctx_len)
        train_data = PretrainData(tok, [(data_dir / "corpus_train.txt").read_text(encoding="utf-8")], block)
        val_data = PretrainData(tok, [(data_dir / "corpus_val.txt").read_text(encoding="utf-8")], block)
        print(f"Corpus : {len(train_data)} jetons train, {len(val_data)} jetons val")
        get_batch = lambda: train_data.batch_random(args.batch_size, gen)  # noqa: E731
    else:
        train_data = InstructData(tok, load_examples(data_dir / "instruct_train.jsonl"), ctx_len)
        val_data = InstructData(tok, load_examples(data_dir / "instruct_val.jsonl"), ctx_len)
        print(f"Instruct : {len(train_data)} exemples train ({train_data.num_target_tokens()} jetons cibles), "
              f"{len(val_data)} val ; écartés (trop longs) : {train_data.dropped}/{val_data.dropped}")
        rng = random.Random(args.seed + start_step)
        order: list[int] = []

        def get_batch():
            nonlocal order
            if len(order) < args.batch_size:
                perm = list(range(len(train_data)))
                rng.shuffle(perm)
                order += perm
            idx, order = order[:args.batch_size], order[args.batch_size:]
            return train_data.batch(idx)

    opt = make_optimizer(model, args.lr, args.weight_decay)
    if opt_state is not None:
        opt.load_state_dict(opt_state)

    # ------------------------------------------------------------------- boucle
    log_path = run_dir / "log.csv"
    new_log = not (args.resume and log_path.exists())
    log_f = open(log_path, "w" if new_log else "a", newline="", encoding="utf-8")
    writer = csv.writer(log_f)
    if new_log:
        writer.writerow(["step", "lr", "train_loss", "val_loss", "val_ppl", "grad_norm", "elapsed_s", "tokens_seen"])
    train_args = {k: v for k, v in vars(args).items()}
    t0 = time.time()
    tokens_seen, running, last_val = 0, None, None
    history: list[dict] = []
    step = start_step
    stopped_early = False

    def checkpoint(name: str, val_loss: float) -> None:
        metrics = {"val_loss": val_loss, "val_ppl": math.exp(min(val_loss, 50)), "best_val_loss": best_val,
                   "train_loss_ema": running, "step": step, "elapsed_s": round(time.time() - t0, 1)}
        save_checkpoint(run_dir / name, model, tok, step=step, stage=args.stage, run_name=run_name,
                        metrics=metrics, train_args=train_args, optimizer=opt)

    while step < args.max_steps:
        lr = lr_at(step, args.max_steps, args.warmup, args.lr, args.min_lr)
        for g in opt.param_groups:
            g["lr"] = lr
        xb, yb = get_batch()
        loss, gnorm = train_step(model, opt, xb, yb, args.grad_clip)
        tokens_seen += int((yb != -100).sum())
        running = loss if running is None else 0.95 * running + 0.05 * loss
        step += 1
        timeout = args.max_minutes is not None and (time.time() - t0) / 60 > args.max_minutes
        if step % args.eval_every == 0 or step == args.max_steps or timeout:
            last_val = evaluate_loss(model, val_data, 32)
            elapsed = time.time() - t0
            writer.writerow([step, f"{lr:.6f}", f"{running:.4f}", f"{last_val:.4f}", f"{math.exp(min(last_val, 50)):.2f}",
                             f"{gnorm:.3f}", f"{elapsed:.1f}", tokens_seen])
            log_f.flush()
            history.append({"step": step, "train_loss_ema": round(running, 4), "val_loss": round(last_val, 4)})
            improved = last_val < best_val
            if improved:
                best_val = last_val
                checkpoint("ckpt_best.pt", last_val)
            checkpoint("ckpt_last.pt", last_val)
            print(f"pas {step:5d} | lr {lr:.2e} | perte train (EMA) {running:.3f} | perte val {last_val:.3f} "
                  f"(ppl {math.exp(min(last_val, 50)):.1f}){' *' if improved else ''} | {elapsed / 60:.1f} min", flush=True)
        if timeout:
            stopped_early = True
            print("Arrêt : budget de temps atteint.")
            break
    log_f.close()

    tok.save(run_dir / "tokenizer.json")
    write_json(run_dir / "config.json", {"model_config": model.cfg.to_dict(), "train_args": train_args,
                                         "num_parameters": model.num_parameters()})
    summary = {
        "run_name": run_name, "stage": args.stage, "steps": step, "stopped_early": stopped_early,
        "num_parameters": model.num_parameters(), "best_val_loss": best_val,
        "best_val_ppl": math.exp(min(best_val, 50)), "final_val_loss": last_val,
        "final_train_loss_ema": running, "train_minutes": round((time.time() - t0) / 60, 2),
        "threads": torch.get_num_threads(), "history": history,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    write_json(run_dir / "metrics.json", summary)
    if args.stage == "instruct" and (run_dir / "ckpt_best.pt").exists():
        # manifest lu par l'adaptateur backend (voir ml/PLUGIN_GUIDE.md)
        write_json(run_dir / "manifest.json", {
            "name": run_name.lower(), "version": "0.1.0", "format": "qrya-gpt-ckpt-v1",
            "weights": "ckpt_best.pt", "tokenizer": "tokenizer.json", "entrypoint": "qrya_gpt.plugin:load",
            "item_types": ["mcq", "true_false", "open", "flashcard", "summary"], "language": "fr",
            "requires": ["torch"], "description": f"QRYA-GPT {model.num_parameters():,} paramètres, {step} pas",
            "metrics": {"best_val_loss": best_val, "steps": step},
        })
    print(json.dumps({k: v for k, v in summary.items() if k != "history"}, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
