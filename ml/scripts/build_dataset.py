"""Construit les jeux train/val reproductibles et entraîne le tokenizer BPE.

Usage (depuis la racine du dépôt) :
    .venv-ml\\Scripts\\python ml\\scripts\\build_dataset.py --seed 42

Sorties (ml/data/processed/) :
    corpus_train.txt, corpus_val.txt      texte brut (pré-entraînement)
    instruct_train.jsonl, instruct_val.jsonl  paires synthétiques par gabarits
    tokenizer.json                        tokenizer BPE appris sur le split train
    stats.json                            tailles, provenance, graine
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))

from qrya_gpt.dataset import build_examples, load_corpus, pretrain_texts, split_sections  # noqa: E402
from qrya_gpt.formats import parse_fields, target_ids  # noqa: E402
from qrya_gpt.tokenizer import BPETokenizer  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=str(ML_DIR / "data" / "corpus"))
    ap.add_argument("--out", default=str(ML_DIR / "data" / "processed"))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--val-fraction", type=float, default=0.15)
    ap.add_argument("--vocab-size", type=int, default=2048)
    ap.add_argument("--windows-per-def", type=int, default=3)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sections = load_corpus(args.corpus)
    if not sections:
        sys.exit(f"Aucune section trouvée dans {args.corpus}")
    train_s, val_s = split_sections(sections, args.val_fraction, args.seed)
    train_ex = build_examples(train_s, seed=args.seed, windows_per_def=args.windows_per_def)
    val_ex = build_examples(val_s, seed=args.seed + 1, windows_per_def=1)

    # Sanity check : chaque exemple produit doit être conforme à la grammaire.
    for ex in train_ex + val_ex:
        parse_fields(ex.task, ex.fields)

    (out / "corpus_train.txt").write_text("\n\n".join(pretrain_texts(train_s)), encoding="utf-8")
    (out / "corpus_val.txt").write_text("\n\n".join(pretrain_texts(val_s)), encoding="utf-8")
    for name, exs in (("instruct_train.jsonl", train_ex), ("instruct_val.jsonl", val_ex)):
        with open(out / name, "w", encoding="utf-8") as f:
            for ex in exs:
                f.write(json.dumps(asdict(ex), ensure_ascii=False) + "\n")

    # Tokenizer appris uniquement sur le split train (corpus + textes des exemples).
    tok_texts = pretrain_texts(train_s) + [ex.context for ex in train_ex[:500]] + \
        [" ".join(t for _, t in ex.fields) for ex in train_ex]
    tok = BPETokenizer.train(tok_texts, vocab_size=args.vocab_size)
    tok.save(out / "tokenizer.json")

    def tok_len(exs):
        lens = [len(tok.encode(ex.context)) + len(target_ids(tok, ex.fields)) + 3 for ex in exs]
        return {"max": max(lens), "mean": round(sum(lens) / len(lens), 1)} if lens else {}

    corpus_files = sorted(Path(args.corpus).glob("*.txt"))
    stats = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": args.seed,
        "provenance": {
            "corpus": "Textes français originaux rédigés localement pour ce projet (vulgarisation générale), "
                      "voir ml/README.md. Aucun texte téléchargé.",
            "instruct": "Paires SYNTHÉTIQUES générées par règles (gabarits) à partir des phrases "
                        "définitoires du corpus ; non rédigées par un humain.",
        },
        "corpus_files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in corpus_files},
        "sections": {"total": len(sections), "train": len(train_s), "val": len(val_s),
                     "val_titles": [s.title for s in val_s]},
        "corpus_chars": {"train": sum(len(s.text) for s in train_s), "val": sum(len(s.text) for s in val_s)},
        "corpus_words": {"train": sum(len(s.text.split()) for s in train_s),
                         "val": sum(len(s.text.split()) for s in val_s)},
        "instruct_examples": {"train": len(train_ex), "val": len(val_ex),
                              "train_by_task": dict(Counter(e.task for e in train_ex)),
                              "val_by_task": dict(Counter(e.task for e in val_ex))},
        "tokenizer": {"vocab_size": tok.vocab_size, "merges": len(tok.merges),
                      "corpus_train_tokens": sum(len(tok.encode(t)) for t in pretrain_texts(train_s)),
                      "corpus_val_tokens": sum(len(tok.encode(t)) for t in pretrain_texts(val_s))},
        "instruct_seq_tokens": {"train": tok_len(train_ex), "val": tok_len(val_ex)},
    }
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
