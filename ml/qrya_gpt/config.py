"""Configuration du modèle GPT (inspirée de GPT_CONFIG_124M du lab 3, réduite pour le CPU)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class GPTConfig:
    vocab_size: int = 2048
    context_length: int = 384  # nombre max de jetons vus par le modèle
    emb_dim: int = 128  # dimension des plongements (d_model)
    n_heads: int = 4  # têtes d'attention (emb_dim doit être divisible)
    n_layers: int = 4  # blocs Transformer empilés
    drop_rate: float = 0.1
    qkv_bias: bool = False
    tie_weights: bool = True  # partage tok_emb <-> out_head (weight tying)

    def __post_init__(self) -> None:
        if self.emb_dim % self.n_heads != 0:
            raise ValueError("emb_dim doit être divisible par n_heads")
        if self.vocab_size < 1 or self.context_length < 1:
            raise ValueError("vocab_size et context_length doivent être positifs")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "GPTConfig":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


# Presets adaptés au CPU (quelques centaines de milliers à quelques millions de paramètres).
PRESETS: dict[str, GPTConfig] = {
    # ~1 M de paramètres avec un vocabulaire de 2048
    "tiny": GPTConfig(emb_dim=128, n_heads=4, n_layers=4, context_length=384),
    # ~3,3 M de paramètres avec un vocabulaire de 2048
    "small": GPTConfig(emb_dim=192, n_heads=6, n_layers=6, context_length=384),
    # pour les tests unitaires (très rapide)
    "test": GPTConfig(vocab_size=300, emb_dim=32, n_heads=2, n_layers=2, context_length=64, drop_rate=0.0),
}


def get_config(preset: str, **overrides) -> GPTConfig:
    if preset not in PRESETS:
        raise KeyError(f"preset inconnu : {preset} (choix : {', '.join(PRESETS)})")
    return replace(PRESETS[preset], **overrides)
