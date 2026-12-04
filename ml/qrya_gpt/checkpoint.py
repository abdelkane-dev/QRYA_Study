"""Sauvegarde / chargement des checkpoints (modèle + tokenizer + config + métriques + date)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import torch

from .config import GPTConfig
from .model import GPTModel
from .tokenizer import BPETokenizer

CKPT_FORMAT = "qrya-gpt-ckpt"
CKPT_VERSION = 1


def save_checkpoint(path: str | Path, model: GPTModel, tokenizer: BPETokenizer, *, step: int,
                    stage: str, run_name: str, metrics: dict, train_args: dict,
                    optimizer: torch.optim.Optimizer | None = None, extra: dict | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": CKPT_FORMAT,
        "version": CKPT_VERSION,
        "run_name": run_name,
        "stage": stage,  # "pretrain" ou "instruct"
        "step": step,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "torch_version": str(torch.__version__),
        "model_config": model.cfg.to_dict(),
        "num_parameters": model.num_parameters(),
        "model": model.state_dict(),
        "tokenizer": tokenizer.to_dict(),
        "metrics": metrics,
        "train_args": train_args,
        "optimizer": optimizer.state_dict() if optimizer is not None else None,
        "extra": extra or {},
    }
    tmp = path.with_suffix(".tmp")
    torch.save(payload, tmp)
    tmp.replace(path)  # écriture atomique


def load_checkpoint(path: str | Path, map_location: str = "cpu") -> dict:
    # weights_only=True : refuse le code arbitraire (pickle) ; le contenu est de simples tenseurs/dicts.
    # TorchVersion (sous-classe de str) est autorisée pour les checkpoints des premières versions.
    from torch.torch_version import TorchVersion

    with torch.serialization.safe_globals([TorchVersion]):
        payload = torch.load(Path(path), map_location=map_location, weights_only=True)
    if payload.get("format") != CKPT_FORMAT:
        raise ValueError(f"{path} n'est pas un checkpoint QRYA-GPT")
    return payload


def model_from_checkpoint(payload: dict) -> tuple[GPTModel, BPETokenizer]:
    cfg = GPTConfig.from_dict(payload["model_config"])
    model = GPTModel(cfg)
    model.load_state_dict(payload["model"])
    model.eval()
    tok = BPETokenizer.from_dict(payload["tokenizer"])
    return model, tok


def write_json(path: str | Path, data: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
