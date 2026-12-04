"""Plugin de référence pour l'adaptateur backend (entrypoint « qrya_gpt.plugin:load »).

Contrat (voir ml/PLUGIN_GUIDE.md) :
    load(model_dir: Path, manifest: dict) -> objet
    objet.generate_item(task: str, context: str, seed: int) -> dict | None
Le dict renvoyé suit le contrat backend (type, question, options, correct_answer, explanation...),
SANS `source` ni `difficulty` (ajoutés par l'adaptateur). None = sortie inexploitable.
"""
from __future__ import annotations

from pathlib import Path

import torch

from .checkpoint import load_checkpoint, model_from_checkpoint
from .generate import GenConfig, generate_constrained
from .tokenizer import BPETokenizer

FORMAT = "qrya-gpt-ckpt-v1"


class QryaGptPlugin:
    def __init__(self, model, tokenizer, cfg: GenConfig) -> None:
        self.model, self.tokenizer, self.cfg = model, tokenizer, cfg

    def generate_item(self, task: str, context: str, seed: int = 0) -> dict | None:
        gen = torch.Generator().manual_seed(seed)
        out = generate_constrained(self.model, self.tokenizer, task, context, self.cfg, gen)
        return out.item  # None si la sortie ne respecte pas la grammaire


def load(model_dir: Path, manifest: dict) -> QryaGptPlugin:
    if manifest.get("format") != FORMAT:
        raise ValueError(f"format attendu {FORMAT!r}, reçu {manifest.get('format')!r}")
    payload = load_checkpoint(Path(model_dir) / manifest["weights"])
    if payload.get("stage") != "instruct":
        raise ValueError("checkpoint non adapté à la génération pédagogique (stage != instruct)")
    model, _ = model_from_checkpoint(payload)
    tokenizer = BPETokenizer.load(Path(model_dir) / manifest["tokenizer"])
    gen_cfg = GenConfig(**manifest.get("generation", {})) if manifest.get("generation") else GenConfig()
    return QryaGptPlugin(model, tokenizer, gen_cfg)
