"""QRYA-GPT : petit GPT décodeur construit from scratch (PyTorch, CPU).

Modules :
- tokenizer : BPE niveau octet, jetons spéciaux de format
- config    : hyperparamètres du modèle (presets tiny / small)
- model     : GPT (embeddings, blocs Transformer pré-LayerNorm, attention causale)
- formats   : sérialisation des items pédagogiques <-> texte balisé
- dataset   : corpus, exemples instruction, tenseurs
- train     : boucle d'entraînement (AdamW, warmup+cosine, checkpoints)
- generate  : échantillonnage (température, top-k, top-p) + décodage structuré
- evaluate  : perplexité, taux de sorties valides, temps, taille
"""

__version__ = "0.1.0"
